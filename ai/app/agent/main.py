"""배정받은 LiveKit 방에서 지원자의 마이크를 Soniox STT로 전달하고, 질문을 음성으로 말한다.

배정 정보가 있는 면접은 InterviewRunner로 첫 질문부터 마지막 답변까지 진행한다.
그룹 면접 배정 정보(kind GROUP)는 GroupInterviewRunner가 면접방 정보를 따라 진행한다(AI 명세 6.7).
배정 정보가 없는 시험 방(connect --room)은 지금처럼 자막만 처리한다.
"""

import asyncio
import functools
import logging
import os
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Coroutine, Mapping
from contextlib import AsyncExitStack
from dataclasses import replace
from datetime import datetime
from typing import Any

from livekit import rtc
from livekit.agents import AgentServer, AutoSubscribe, JobContext, JobRequest, cli

from app.agent.answer_capture import AnswerCapture, CapturedAnswer
from app.agent.answer_delivery import AnswerDelivery
from app.agent.answer_rpc import ANSWER_STATE_METHOD, ANSWER_SUBMIT_METHOD
from app.agent.assignment import Assignment, AssignmentError, GroupAssignment, parse_assignment
from app.agent.attitude import ATTITUDE_METHOD, AttitudePublisher
from app.agent.followup import followup_generator, group_followup_judge
from app.agent.group_interview import (
    GROUP_ANSWER_TOPIC,
    GroupInterviewRunner,
    RoomVoice,
    per_participant,
)
from app.agent.group_room import RoomInfoTracker
from app.agent.impression import FRAME_TOPIC, ImpressionJudge, ImpressionRecorder, read_frame
from app.agent.interview import FinishedAnswer, InterviewRunner
from app.agent.jev import JevJudge
from app.agent.metrics import ACTIVE_INTERVIEWS, METRICS_DIR, METRICS_PORT
from app.agent.praise import load_praises
from app.agent.question import QuestionSpeaker, publish_voice
from app.agent.reaction import CHAT_INPUT_METHOD, REACTION_METHOD, ReactionStream
from app.agent.rejection import (
    is_group_room,
    rejected_group_id,
    rejected_session_id,
    send_group_rejection,
    send_rejection,
)
from app.agent.room_closed import closed_by_livekit, send_room_closed
from app.agent.stt import CHUNK_MS, SAMPLE_RATE, SonioxSTT, SttSettings, SttState
from app.agent.transcript import TranscriptPublisher
from app.agent.tts import ElevenLabsTTS
from app.common.answer import SpeechToken
from app.common.redis import create_publisher_redis
from app.common.results import GROUP_RESULT_QUEUE_KEY, FailureReason, ResultPublisher
from app.common.session import GROUP_CANDIDATE_PREFIX, InterviewMode, Persona, group_candidate
from app.common.settings import Settings, load_settings
from app.interview.realtime.progress import ProgressMessage, group_answer_completed
from app.interview.realtime.sentence import Sentence

log = logging.getLogger(__name__)
# 미리 실행해 두는 프로세스 수를 정하는 환경 변수. Infra가 서버 사양에 맞춰 조정한다
IDLE_PROCESSES_ENV = "AGENT_IDLE_PROCESSES"


def idle_process_options(env: Mapping[str, str]) -> dict[str, Any]:
    """AgentServer에 전달할 미리 실행해 두는 프로세스 수 인자를 반환한다.

    환경 변수가 없으면 빈 딕셔너리를 반환해 라이브러리 기본값(운영 모드: CPU 수)을 사용한다.
    0 이상의 정수가 아니면 ValueError를 발생시켜 에이전트를 시작하지 않는다.
    """
    raw = env.get(IDLE_PROCESSES_ENV, "").strip()
    if not raw:
        return {}
    if not (raw.isascii() and raw.isdigit()):
        raise ValueError(f"{IDLE_PROCESSES_ENV}는 0 이상의 정수여야 한다: {raw!r}")
    return {"num_idle_processes": int(raw)}


def create_server(env: Mapping[str, str]) -> AgentServer:
    """면접 에이전트 서버를 생성한다. 미리 실행해 두는 프로세스 수는 env에서 읽는다.

    0이면 첫 면접을 준비하는 동안 다음 배정을 거절하고, LiveKit은 그 배정을 다시 시도하지 않는다.
    진행 중인 면접이 없으면 라이브러리가 준비 중인 면접의 부하를 70% ÷ 이 값으로 추정하기 때문이다.
    """
    return AgentServer(
        **idle_process_options(env),
        prometheus_port=METRICS_PORT,
        prometheus_multiproc_dir=METRICS_DIR,
    )


server = create_server(os.environ)
# AI 명세 6.1: 화상 녹화 파일 이름이 참가자 이름으로 시작하므로(7장) 이 이름으로 들어온다
AGENT_IDENTITY = "interviewer"
# AI 명세 6.1: 지원자 참가자 이름(BE가 발급하는 입장 토큰의 identity)
CANDIDATE_IDENTITY = "candidate"
# 화면이 응답하지 않아도 진행이 늦어지지 않도록 기다리는 상한(초)
STATE_RPC_TIMEOUT = 3.0


@functools.cache
def agent_results() -> ResultPublisher:
    """배정 거절·면접방 닫힘을 전송하는 결과 전송기다. 처음 전송할 때 생성한다."""
    return ResultPublisher(create_publisher_redis(load_settings(os.environ)))


@functools.cache
def group_results() -> ResultPublisher:
    """그룹 면접 결과 큐(ai:results:group) 전송기다(AI 명세 6.7). 처음 전송할 때 생성한다."""
    return ResultPublisher(
        create_publisher_redis(load_settings(os.environ)), queue=GROUP_RESULT_QUEUE_KEY
    )


async def accept_request(
    request: JobRequest,
    *,
    results: Callable[[], ResultPublisher] = agent_results,
    group: Callable[[], ResultPublisher] = group_results,
) -> None:
    """형식이 틀린 배정 정보로 온 배정은 방에 들어가기 전에 거절하고 BE에 알린다.

    배정 정보가 있으면 BE가 연 실제 면접이고(AI 명세 6.1), 틀린 배정 정보로는 질문을 진행할 수 없다.
    방에 들어가 자막만 보내면 지원자는 오지 않을 질문을 기다리게 된다.
    같은 배정 정보로는 다른 작업자도 진행할 수 없으므로 다른 작업자에게 넘기지 않는다.
    """
    metadata = _metadata(request.job.metadata)
    if metadata is not None:
        try:
            parse_assignment(metadata)
        except AssignmentError as e:
            log.error("배정 정보가 올바르지 않아 배정을 거절한다: %s", e)
            await request.reject(terminate=True)
            room = request.room.name
            if is_group_room(metadata, room):
                group_id = rejected_group_id(metadata, room)
                await send_group_rejection(group(), group_id, FailureReason.INVALID_ASSIGNMENT)
                return
            session_id = rejected_session_id(metadata, room)
            await send_rejection(results(), session_id, FailureReason.INVALID_ASSIGNMENT)
            return
    await request.accept(name=AGENT_IDENTITY, identity=AGENT_IDENTITY)


def job_assignment(ctx: JobContext) -> Assignment | GroupAssignment | None:
    """BE 배정 없이 테스트 방에 직접 연결하면(connect --room) 배정 정보가 없어 질문하지 않는다.

    형식이 틀린 배정 정보는 accept_request가 거절하므로 여기까지 오지 않는다.
    """
    metadata = _metadata(ctx.job.metadata)
    return None if metadata is None else parse_assignment(metadata)


def _metadata(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


async def entrypoint(ctx: JobContext) -> None:
    settings = SttSettings.from_env(os.environ)
    assignment = job_assignment(ctx)
    closed = asyncio.Event()
    transcription: asyncio.Task[None] | None = None
    interviewing: asyncio.Task[None] | None = None
    speaker: QuestionSpeaker | None = None
    disconnected: rtc.DisconnectReason | None = None

    def on_disconnected(reason: rtc.DisconnectReason) -> None:
        nonlocal disconnected
        disconnected = reason
        closed.set()

    async def on_shutdown() -> None:
        closed.set()

    ctx.room.on("disconnected", on_disconnected)
    ctx.add_shutdown_callback(on_shutdown)
    try:
        await ctx.connect(auto_subscribe=AutoSubscribe.SUBSCRIBE_NONE)
        log.info("LiveKit 방 참가 완료", extra={"room": ctx.room.name})
        work: asyncio.Task[None]
        if isinstance(assignment, GroupAssignment):
            interviewing = asyncio.create_task(
                counted_interview(run_group_interview(ctx, closed, settings, assignment))
            )
            work = interviewing
        elif assignment is not None:
            speaker = question_speaker(ctx, assignment)
            interviewing = asyncio.create_task(
                counted_interview(run_interview(ctx, closed, settings, speaker, assignment))
            )
            work = interviewing
        else:
            transcription = asyncio.create_task(transcribe_room(ctx, closed, settings))
            work = transcription
        stop = asyncio.create_task(closed.wait())
        try:
            done, _ = await asyncio.wait((work, stop), return_when=asyncio.FIRST_COMPLETED)
            if work in done:
                await work
        finally:
            stop.cancel()
            await asyncio.gather(stop, return_exceptions=True)
    finally:
        closed.set()
        try:
            # 면접방이 닫히면 말하던 질문 음성과 진행 중인 답변은
            # 전달할 곳이 없으므로 기다리지 않는다
            if interviewing is not None:
                interviewing.cancel()
                await asyncio.gather(interviewing, return_exceptions=True)
            if speaker is not None:
                await speaker.aclose()
            if transcription is not None:
                try:
                    await asyncio.wait_for(asyncio.shield(transcription), timeout=20)
                finally:
                    transcription.cancel()
                    await asyncio.gather(transcription, return_exceptions=True)
        finally:
            ctx.room.off("disconnected", on_disconnected)
            log.info("LiveKit 방 연결 종료")
    # 지원자가 모두 떠나 LiveKit이 방을 닫았으면 BE가 면접을 끝내도록 알린다.
    # 배정 없이 테스트 방에 연결했으면 끝낼 면접이 없다.
    # 그룹 면접은 BE가 이탈 · 종료를 직접 확인하므로 보내지 않는다(AI 명세 6.7)
    if isinstance(assignment, Assignment) and closed_by_livekit(disconnected):
        await send_room_closed(agent_results(), assignment.session_id)


class RoomCapture:
    """지원자 마이크를 답변 하나 동안 AnswerCapture로 전달하고 자막을 지원자 화면에 전송한다.

    impressions가 있으면 같은 동안 받은 카메라 사진의 인상 판단도 답변에 담고(AI 명세 6.6),
    판단이 올 때마다 인상 점수를 지원자 화면에 보낸다(6.3 interview.attitude).
    """

    def __init__(
        self,
        room: rtc.Room,
        identity: str,
        settings: SttSettings,
        on_speech: Callable[[], None],
        on_sentence: Callable[[Sentence, str], None],
        on_stt_state: Callable[[SttState], None],
        impressions: ImpressionRecorder | None = None,
        session_id: int | None = None,
    ) -> None:
        self._room = room
        self._identity = identity
        self._impressions = impressions
        self._attitude = (
            None
            if impressions is None or session_id is None
            else AttitudePublisher(
                lambda payload: send_room_message(
                    room.local_participant, identity, ATTITUDE_METHOD, payload
                ),
                session_id,
            )
        )
        self._on_stt_state = on_stt_state
        self._stop = asyncio.Event()
        self._publisher = TranscriptPublisher(room.local_participant, identity)
        self._capture = AnswerCapture(
            lambda on_update, on_state: SonioxSTT(settings, on_update=on_update, on_state=on_state),
            on_speech=on_speech,
            on_update=self._publisher.update,
            on_sentence=on_sentence,
            on_stt_state=self._stt_state,
        )

    async def run(self) -> CapturedAnswer:
        participant = self._room.remote_participants.get(self._identity)
        if participant is None:
            raise RuntimeError("지원자가 면접방에 없다")
        stream = rtc.AudioStream.from_participant(
            participant=participant,
            track_source=rtc.TrackSource.SOURCE_MICROPHONE,
            sample_rate=SAMPLE_RATE,
            num_channels=1,
            frame_size_ms=CHUNK_MS,
        )
        chunks = audio_chunks(stream, self._stop)
        if self._impressions is not None:
            self._impressions.start(None if self._attitude is None else self._attitude.update)
        try:
            answer = await self._capture.run(chunks)
        finally:
            await chunks.aclose()
            await stream.aclose()
        if self._impressions is None:
            return answer
        return replace(answer, impressions=self._impressions.stop())

    def stop(self) -> None:
        self._stop.set()

    def snapshot(self) -> CapturedAnswer:
        answer = self._capture.snapshot()
        if self._impressions is None:
            return answer
        return replace(answer, impressions=self._impressions.judged())

    def answer_tokens(self) -> tuple[SpeechToken, ...] | None:
        return self._capture.answer_tokens()

    def fail(self) -> None:
        self._publisher.fail()

    def _stt_state(self, state: SttState) -> None:
        if state is SttState.RECONNECTED:
            self._publisher.reconnected()
        self._on_stt_state(state)

    async def aclose(self) -> None:
        self._stop.set()
        if self._impressions is not None:
            # 폐기한 답변(퇴장 등)에서 판단 중이던 사진은 다음 답변에 섞이지 않게 버린다
            self._impressions.stop()
        if self._attitude is not None:
            await self._attitude.aclose()
        await self._publisher.aclose()


async def counted_interview(interview: Coroutine[Any, Any, None]) -> None:
    """면접을 진행하는 동안 진행 중인 면접 수에 포함한다. 취소·실패로 끝나도 수에서 뺀다."""
    ACTIVE_INTERVIEWS.inc()
    try:
        await interview
    finally:
        ACTIVE_INTERVIEWS.dec()


async def send_room_message(
    participant: rtc.LocalParticipant, destination: str, method: str, payload: str
) -> None:
    """화면이 받지 못해도(처리 함수 없음·응답 지연) 면접은 계속 진행한다(AI 명세 6.3)."""
    try:
        await asyncio.wait_for(
            participant.perform_rpc(
                destination_identity=destination,
                method=method,
                payload=payload,
                response_timeout=STATE_RPC_TIMEOUT,
            ),
            timeout=STATE_RPC_TIMEOUT,
        )
    except (rtc.RpcError, TimeoutError) as e:
        code = e.code if isinstance(e, rtc.RpcError) else "timeout"
        log.info("면접방 메시지 화면 전달 실패 method=%s code=%s", method, code)


async def run_interview(
    ctx: JobContext,
    closed: asyncio.Event,
    settings: SttSettings,
    speaker: QuestionSpeaker,
    assignment: Assignment,
) -> None:
    """배정 정보가 있는 면접을 진행한다.

    마지막 질문 뒤에도 BE가 면접방을 닫을 때까지 남는다(AI 명세 6.1).
    채팅 면접은 음성을 듣지 않으므로 지원자 마이크를 구독하지 않는다.
    """
    room = ctx.room
    video = assignment.mode is InterviewMode.VIDEO
    common = load_settings(os.environ)
    results = ResultPublisher(create_publisher_redis(common))
    impressions = impression_recorder(common) if video else None
    delivery = AnswerDelivery(
        assignment.session_id,
        results,
        SAMPLE_RATE,
        impression_model=None if impressions is None else impressions.model,
    )
    judge = reaction_judge(common, off_topic=video)
    reactions = (
        None
        if judge is None
        else _reaction_stream(
            room,
            assignment,
            judge,
            # 꼬리질문이면 배정 정보의 예비 질문이 아니라 실제로 출제한 질문으로 판단한다
            question=lambda seq: runner.question(seq),
            criteria=lambda seq: runner.criteria(seq),
        )
    )
    runner = InterviewRunner(
        assignment,
        speaker,
        lambda identity, on_speech, on_sentence, on_stt_state: RoomCapture(
            room,
            identity,
            settings,
            on_speech,
            on_sentence,
            on_stt_state,
            impressions,
            assignment.session_id,
        ),
        lambda destination, payload: send_room_message(
            room.local_participant, destination, ANSWER_STATE_METHOD, payload
        ),
        on_answer=delivery.deliver,
        reactions=reactions,
        followups=followup_generator(common),
        praises=load_praises() if assignment.persona is Persona.DUCK else None,
    )

    async with AsyncExitStack() as cleanup:
        if judge is not None:
            cleanup.push_async_callback(judge.aclose)
        _watch_room(cleanup, room, runner, impressions, video=video)
        await speaker.publish_track()
        await runner.run()
        await closed.wait()


async def run_group_interview(
    ctx: JobContext,
    closed: asyncio.Event,
    settings: SttSettings,
    assignment: GroupAssignment,
) -> None:
    """그룹 면접을 진행한다. 그룹이 끝나도 BE가 면접방을 지울 때까지 남는다(AI 명세 6.7)."""
    room = ctx.room
    video = assignment.mode is InterviewMode.VIDEO
    common = load_settings(os.environ)
    results = ResultPublisher(create_publisher_redis(common), queue=GROUP_RESULT_QUEUE_KEY)
    impressions = impression_recorder(common) if video else None
    judge = reaction_judge(common, off_topic=video)
    tts = ElevenLabsTTS(common.elevenlabs_api_key)
    if not tts.configured:
        log.warning("ELEVENLABS_API_KEY가 없어 질문 음성 없이 진행한다")
    tracker = RoomInfoTracker()

    async def send(destination: str, method: str, payload: str) -> None:
        await send_room_message(room.local_participant, destination, method, payload)

    async def publish(message: ProgressMessage) -> None:
        await asyncio.to_thread(message.publish, results)

    async def deliver(
        session_id: int, finished: FinishedAnswer, turn_version: int, ended_at: datetime
    ) -> bool:
        delivery = AnswerDelivery(
            session_id,
            results,
            SAMPLE_RATE,
            impression_model=None if impressions is None else impressions.model,
            build=functools.partial(
                group_answer_completed, turn_version=turn_version, answer_ended_at=ended_at
            ),
        )
        return await delivery.deliver(finished)

    async def broadcast_reaction(_destination: str, payload: str) -> None:
        # 리액션은 방의 지원자 모두에게 보낸다. 누구 차례인지는 본문의 sessionId로 안다(AI 명세 6.7)
        await asyncio.gather(
            *(
                send(identity, REACTION_METHOD, payload)
                for identity in room.remote_participants
                if identity.startswith(GROUP_CANDIDATE_PREFIX)
            )
        )

    def reactions(session_id: int) -> ReactionStream | None:
        if judge is None:
            return None
        return ReactionStream(
            session_id,
            judge,
            broadcast_reaction,
            question=lambda seq: runner.question(session_id, seq),
            criteria=lambda seq: runner.criteria(session_id, seq),
            latest_only=not video,
            persona=assignment.persona if video else None,
        )

    source = await publish_voice(room.local_participant)
    voice = RoomVoice(tts, source, assignment.persona)
    runner = GroupInterviewRunner(
        assignment,
        voice,
        send,
        publish,
        lambda identity, session_id, on_speech, on_sentence, on_stt_state: RoomCapture(
            room,
            identity,
            settings,
            on_speech,
            on_sentence,
            on_stt_state,
            impressions,
            session_id,
        ),
        deliver,
        tracker,
        subscribe=functools.partial(_subscribe_only, room),
        reactions=per_participant(reactions),
        praises=load_praises() if assignment.persona is Persona.DUCK else None,
        followups=group_followup_judge(common),
    )

    async with AsyncExitStack() as cleanup:
        cleanup.push_async_callback(voice.aclose)
        if judge is not None:
            cleanup.push_async_callback(judge.aclose)
        _watch_group_room(cleanup, room, runner, tracker, impressions, video=video)
        await runner.run()
        await closed.wait()


def _subscribe_only(room: rtc.Room, session_id: int) -> None:
    """그룹 면접에서 그 사람 마이크만 구독한다."""
    target = group_candidate(session_id)
    for participant in room.remote_participants.values():
        for pub in participant.track_publications.values():
            if pub.source == rtc.TrackSource.SOURCE_MICROPHONE:
                pub.set_subscribed(participant.identity == target)


def _watch_group_room(
    cleanup: AsyncExitStack,
    room: rtc.Room,
    runner: GroupInterviewRunner,
    tracker: RoomInfoTracker,
    impressions: ImpressionRecorder | None,
    *,
    video: bool,
) -> None:
    """그룹 면접방 이벤트와 RPC 처리 함수를 등록하고, 면접이 끝나면 해제하도록 cleanup에 넣는다."""

    def info_changed(_old: str, new: str) -> None:
        info = tracker.update(new)
        if info is not None:
            runner.room_info_changed(info)

    def subscribe(pub: rtc.RemoteTrackPublication, owner: rtc.RemoteParticipant) -> None:
        if pub.source == rtc.TrackSource.SOURCE_MICROPHONE:
            pub.set_subscribed(owner.identity == runner.subscribed_identity)

    def joined(participant: rtc.RemoteParticipant) -> None:
        for pub in participant.track_publications.values():
            subscribe(pub, participant)
        runner.candidate_joined(participant.identity)

    def left(participant: rtc.RemoteParticipant) -> None:
        runner.candidate_left(participant.identity)

    def data_received(packet: rtc.DataPacket) -> None:
        # 채팅 최종 답변은 BE 서버가 보낸다(보낸 참가자 없음). 지원자가 보낸 같은 주제는 받지 않는다
        if packet.topic == GROUP_ANSWER_TOPIC and packet.participant is None:
            runner.group_answer_received(packet.data.decode("utf-8", errors="replace"))

    def frame_received(reader: rtc.ByteStreamReader, identity: str) -> None:
        # 지금 답변자 사진만 판단한다(AI 명세 6.7)
        if impressions is None or identity != runner.answering_identity:
            reader.close()
            return
        impressions.receive(lambda: read_frame(reader))

    if impressions is not None:
        cleanup.push_async_callback(impressions.aclose)
        room.register_byte_stream_handler(FRAME_TOPIC, frame_received)
        cleanup.callback(room.unregister_byte_stream_handler, FRAME_TOPIC)
    room.on("room_metadata_changed", info_changed)
    cleanup.callback(room.off, "room_metadata_changed", info_changed)
    room.on("track_published", subscribe)
    cleanup.callback(room.off, "track_published", subscribe)
    room.on("participant_connected", joined)
    cleanup.callback(room.off, "participant_connected", joined)
    room.on("participant_disconnected", left)
    cleanup.callback(room.off, "participant_disconnected", left)
    room.local_participant.register_rpc_method(
        ANSWER_SUBMIT_METHOD,
        lambda data: runner.submit_requested(data.caller_identity, data.payload),
    )
    cleanup.callback(room.local_participant.unregister_rpc_method, ANSWER_SUBMIT_METHOD)
    if not video:
        room.on("data_received", data_received)
        cleanup.callback(room.off, "data_received", data_received)
        room.local_participant.register_rpc_method(
            CHAT_INPUT_METHOD,
            lambda data: runner.chat_input_received(data.caller_identity, data.payload),
        )
        cleanup.callback(room.local_participant.unregister_rpc_method, CHAT_INPUT_METHOD)
    for participant in room.remote_participants.values():
        joined(participant)
    # BE는 면접방을 만들 때 방 정보를 함께 넣으므로 접속할 때도 읽는다(AI 명세 6.7)
    info_changed("", room.metadata)


def _reaction_stream(
    room: rtc.Room,
    assignment: Assignment,
    judge: JevJudge,
    *,
    question: Callable[[int], str],
    criteria: Callable[[int], str],
) -> ReactionStream:
    video = assignment.mode is InterviewMode.VIDEO
    persona = assignment.persona if video else None
    return ReactionStream(
        assignment.session_id,
        judge,
        lambda destination, payload: send_room_message(
            room.local_participant, destination, REACTION_METHOD, payload
        ),
        question=question,
        criteria=criteria,
        latest_only=not video,
        persona=persona,
    )


def _watch_room(
    cleanup: AsyncExitStack,
    room: rtc.Room,
    runner: InterviewRunner,
    impressions: ImpressionRecorder | None,
    *,
    video: bool,
) -> None:
    """면접방 이벤트와 RPC 처리 함수를 등록하고, 면접이 끝나면 해제하도록 cleanup에 넣는다."""

    def subscribe(pub: rtc.RemoteTrackPublication, owner: rtc.RemoteParticipant) -> None:
        if (
            video
            and owner.identity == CANDIDATE_IDENTITY
            and pub.source == rtc.TrackSource.SOURCE_MICROPHONE
        ):
            pub.set_subscribed(True)

    def joined(participant: rtc.RemoteParticipant) -> None:
        if participant.identity != CANDIDATE_IDENTITY:
            return
        for pub in participant.track_publications.values():
            subscribe(pub, participant)
        runner.candidate_joined(participant.identity)

    def left(participant: rtc.RemoteParticipant) -> None:
        runner.candidate_left(participant.identity)

    def frame_received(reader: rtc.ByteStreamReader, identity: str) -> None:
        if impressions is None or identity != CANDIDATE_IDENTITY:
            reader.close()
            return
        impressions.receive(lambda: read_frame(reader))

    if impressions is not None:
        cleanup.push_async_callback(impressions.aclose)
        room.register_byte_stream_handler(FRAME_TOPIC, frame_received)
        cleanup.callback(room.unregister_byte_stream_handler, FRAME_TOPIC)
    room.on("track_published", subscribe)
    cleanup.callback(room.off, "track_published", subscribe)
    room.on("participant_connected", joined)
    cleanup.callback(room.off, "participant_connected", joined)
    room.on("participant_disconnected", left)
    cleanup.callback(room.off, "participant_disconnected", left)
    room.local_participant.register_rpc_method(
        ANSWER_SUBMIT_METHOD, lambda data: runner.submit_requested(data.payload)
    )
    cleanup.callback(room.local_participant.unregister_rpc_method, ANSWER_SUBMIT_METHOD)
    if not video:
        room.local_participant.register_rpc_method(
            CHAT_INPUT_METHOD, lambda data: runner.chat_input_received(data.payload)
        )
        cleanup.callback(room.local_participant.unregister_rpc_method, CHAT_INPUT_METHOD)
    for participant in room.remote_participants.values():
        joined(participant)


def reaction_judge(settings: Settings, *, off_topic: bool = False) -> JevJudge | None:
    if settings.jev_api_key is None:
        # Jev 실패와 같이 리액션 없이 진행한다(AI 명세 6.5).
        # TTS와 같이 실행을 막지 않는다.
        # 리액션이 없어도 면접은 진행할 수 있기 때문이다
        log.warning("JEV_API_KEY가 없어 리액션 없이 진행한다")
        return None
    return JevJudge(settings.jev_api_key, off_topic=off_topic)


def impression_recorder(settings: Settings) -> ImpressionRecorder | None:
    if settings.jev_api_key is None:
        # 리액션과 같이 인상 판단 없이 진행한다(AI 명세 6.5)
        log.warning("JEV_API_KEY가 없어 인상 판단 없이 진행한다")
        return None
    return ImpressionRecorder(ImpressionJudge(settings.jev_api_key))


def question_speaker(ctx: JobContext, assignment: Assignment) -> QuestionSpeaker:
    common = load_settings(os.environ)
    tts = ElevenLabsTTS(common.elevenlabs_api_key)
    if not tts.configured:
        # STT와 달리 실행을 막지 않는다. 질문 음성이 없어도 화면은 질문 글로 진행한다(AI 명세 6.5)
        log.warning("ELEVENLABS_API_KEY가 없어 질문 음성 없이 진행한다")
    return QuestionSpeaker(
        ctx.room.local_participant, assignment, tts, ResultPublisher(create_publisher_redis(common))
    )


async def first_participant(ctx: JobContext, closed: asyncio.Event) -> rtc.RemoteParticipant | None:
    waiting = asyncio.create_task(ctx.wait_for_participant())
    stop = asyncio.create_task(closed.wait())
    try:
        done, _ = await asyncio.wait((waiting, stop), return_when=asyncio.FIRST_COMPLETED)
        return None if stop in done else waiting.result()
    finally:
        waiting.cancel()
        stop.cancel()
        await asyncio.gather(waiting, stop, return_exceptions=True)


async def audio_chunks(
    stream: AsyncIterator[rtc.AudioFrameEvent], closed: asyncio.Event
) -> AsyncGenerator[bytes]:
    stop = asyncio.create_task(closed.wait())
    frame: asyncio.Future[rtc.AudioFrameEvent] | None = None
    try:
        while not closed.is_set():
            frame = asyncio.ensure_future(anext(stream))
            done, _ = await asyncio.wait((frame, stop), return_when=asyncio.FIRST_COMPLETED)
            if stop in done:
                break
            try:
                yield bytes(frame.result().frame.data)
            except StopAsyncIteration:
                return
    finally:
        stop.cancel()
        if frame is not None:
            frame.cancel()
        await asyncio.gather(stop, *([frame] if frame is not None else []), return_exceptions=True)


async def transcribe_room(ctx: JobContext, closed: asyncio.Event, settings: SttSettings) -> None:
    while not closed.is_set():
        if not await transcribe_participant(ctx, closed, settings):
            return


async def transcribe_participant(
    ctx: JobContext, closed: asyncio.Event, settings: SttSettings
) -> bool:
    participant = await first_participant(ctx, closed)
    if participant is None:
        return False

    def subscribe(pub: rtc.RemoteTrackPublication, owner: rtc.RemoteParticipant) -> None:
        if (
            owner.identity == participant.identity
            and pub.source == rtc.TrackSource.SOURCE_MICROPHONE
        ):
            pub.set_subscribed(True)

    capture_closed = asyncio.Event()
    participant_left = False

    async def stop_with_room() -> None:
        await closed.wait()
        capture_closed.set()

    def on_left(owner: rtc.RemoteParticipant) -> None:
        nonlocal participant_left
        if owner.identity == participant.identity:
            participant_left = True
            capture_closed.set()

    publisher = TranscriptPublisher(ctx.room.local_participant, participant.identity)
    stt = SonioxSTT(settings, on_update=publisher.update)
    room_stop = asyncio.create_task(stop_with_room())
    try:
        async with AsyncExitStack() as cleanup:
            ctx.room.on("track_published", subscribe)
            cleanup.callback(ctx.room.off, "track_published", subscribe)
            ctx.room.on("participant_disconnected", on_left)
            cleanup.callback(ctx.room.off, "participant_disconnected", on_left)
            stream = rtc.AudioStream.from_participant(
                participant=participant,
                track_source=rtc.TrackSource.SOURCE_MICROPHONE,
                sample_rate=SAMPLE_RATE,
                num_channels=1,
                frame_size_ms=CHUNK_MS,
            )
            cleanup.push_async_callback(stream.aclose)
            chunks = audio_chunks(stream, capture_closed)
            cleanup.push_async_callback(chunks.aclose)
            for pub in participant.track_publications.values():
                subscribe(pub, participant)
            await stt.run(chunks)
    except Exception:
        publisher.fail()
        raise
    finally:
        try:
            room_stop.cancel()
            await asyncio.gather(room_stop, return_exceptions=True)
        finally:
            try:
                await publisher.aclose()
            finally:
                log.info("STT 수집 종료", extra={"token_count": stt.transcript.final_count})
    return participant_left and not closed.is_set()


server.rtc_session(
    entrypoint,
    agent_name=os.environ.get("LIVEKIT_AGENT_NAME", "a301-interviewer"),
    on_request=accept_request,
)


def main() -> None:
    SttSettings.from_env(os.environ)
    cli.run_app(server)


if __name__ == "__main__":
    main()
