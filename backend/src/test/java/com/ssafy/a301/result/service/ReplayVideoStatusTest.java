package com.ssafy.a301.result.service;

import static org.assertj.core.api.Assertions.assertThat;

import com.ssafy.a301.application.domain.Application;
import com.ssafy.a301.interview.domain.InterviewMode;
import com.ssafy.a301.interview.domain.InterviewSession;
import com.ssafy.a301.interview.domain.Persona;
import com.ssafy.a301.interview.domain.RecordingStatus;
import com.ssafy.a301.result.dto.ResultDtos.VideoStatus;
import com.ssafy.a301.user.domain.User;
import java.time.Duration;
import java.time.OffsetDateTime;
import org.junit.jupiter.api.Test;

/** 합치기 결과가 없으면 대기 상한까지 MERGING이다(API 명세 6.4) */
class ReplayVideoStatusTest {
    private static final OffsetDateTime ENDED = OffsetDateTime.parse("2026-10-27T10:10:00+09:00");
    private static final OffsetDateTime DEADLINE = ENDED.plus(ResultService.MERGE_WAIT);

    @Test
    void mergeWaitIsFifteenMinutes() {
        assertThat(ENDED.plus(ResultService.MERGE_WAIT))
                .isEqualTo(OffsetDateTime.parse("2026-10-27T10:25:00+09:00"));
    }

    @Test
    void readyRecordingIsReadyEvenAfterMergeWait() {
        assertThat(status(RecordingStatus.READY, DEADLINE.plusHours(1)))
                .isEqualTo(VideoStatus.READY);
    }

    @Test
    void failedRecordingIsFailedBeforeMergeWait() {
        assertThat(status(RecordingStatus.FAILED, ENDED)).isEqualTo(VideoStatus.FAILED);
    }

    @Test
    void mergingIsFailedOnlyFromMergeWait() {
        assertThat(status(RecordingStatus.MERGING, DEADLINE.minusSeconds(1)))
                .isEqualTo(VideoStatus.MERGING);
        assertThat(status(RecordingStatus.MERGING, DEADLINE)).isEqualTo(VideoStatus.FAILED);
    }

    @Test
    void missingRecordingFollowsMergeWait() {
        // 녹화 상태를 추가하기 전에 끝나 행이 없는 면접
        assertThat(status(null, DEADLINE.minusSeconds(1))).isEqualTo(VideoStatus.MERGING);
        assertThat(status(null, DEADLINE)).isEqualTo(VideoStatus.FAILED);
    }

    // 그룹 면접은 그룹이 끝난 뒤 합치므로 그룹이 끝나기 전에는 MERGING이고, 기다리는 시간은 그룹 종료부터 센다(docs/그룹면접-설계.md 6.12)
    @Test
    void groupMergeWaitCountsFromGroupEnd() {
        Duration groupWait = Duration.ofMinutes(45);
        assertThat(ResultService.videoStatus(null, null, DEADLINE.plusHours(1), groupWait))
                .isEqualTo(VideoStatus.MERGING);
        OffsetDateTime groupEnded = ENDED.plusMinutes(20);
        OffsetDateTime groupDeadline = groupEnded.plus(groupWait);
        assertThat(
                        ResultService.videoStatus(
                                RecordingStatus.MERGING,
                                groupEnded,
                                groupDeadline.minusSeconds(1),
                                groupWait))
                .isEqualTo(VideoStatus.MERGING);
        assertThat(
                        ResultService.videoStatus(
                                RecordingStatus.MERGING, groupEnded, groupDeadline, groupWait))
                .isEqualTo(VideoStatus.FAILED);
    }

    private static VideoStatus status(RecordingStatus recording, OffsetDateTime now) {
        return ResultService.videoStatus(
                recording, endedSession().getEndedAt(), now, ResultService.MERGE_WAIT);
    }

    private static InterviewSession endedSession() {
        User user = new User("replay-status@example.com", "hash", "녹화");
        Application application = new Application(user, "○○전자", "백엔드 개발자");
        InterviewSession session =
                new InterviewSession(user, application, Persona.DEVIL, InterviewMode.VIDEO);
        session.start(ENDED.minusMinutes(10));
        session.end(ENDED, 1);
        return session;
    }
}
