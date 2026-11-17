-- 질문 보관함 질문의 근거 주장을 id 하나(claim_id)에서 목록(claim_ids)으로 변경한다(AI 명세 2장 claimIds, BE 설계 3장 QuestionPoolItem).
-- 한 질문이 같은 문항의 주장 여러 개를 근거로 삼을 수 있기 때문이다. 이미 있는 행은 주장 id 하나를 1개짜리 목록으로 이전한다.
-- 원복(Rollback): 아래를 실행한 뒤 flyway_schema_history에서 version '33' 행을 삭제한다.
--   ALTER TABLE question_pool_items ADD COLUMN claim_id VARCHAR(50);
--   -- 목록의 첫 id만 남는다
--   UPDATE question_pool_items SET claim_id = claim_ids ->> 0 WHERE claim_ids IS NOT NULL;
--   ALTER TABLE question_pool_items DROP COLUMN claim_ids;

-- 질문이 근거로 삼은 주장 id 목록. 주장 없이 질문 생성 안에서 추출한 주장도 가리킬 수 있으므로 외래키를 설정하지 않는다
ALTER TABLE question_pool_items ADD COLUMN claim_ids JSONB;

UPDATE question_pool_items SET claim_ids = jsonb_build_array(claim_id) WHERE claim_id IS NOT NULL;

ALTER TABLE question_pool_items DROP COLUMN claim_id;
