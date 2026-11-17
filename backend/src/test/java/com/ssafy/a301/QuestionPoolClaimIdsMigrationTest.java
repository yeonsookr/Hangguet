package com.ssafy.a301;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

/**
 * V33 Migration이 이미 있는 보관함 질문의 주장 id 하나를 1개짜리 목록으로 이전하는지 확인한다. 테스트 DB에 임시 스키마를 만들어 V32까지 적용한 뒤 데이터를
 * 추가하고 V33을 적용한다. 애플리케이션 스키마와 커넥션 풀은 변경하지 않고, 끝나면 임시 스키마를 삭제한다.
 */
@SpringBootTest
class QuestionPoolClaimIdsMigrationTest {
    private final String schema = "v32_it_" + UUID.randomUUID().toString().replace("-", "");

    @Value("${spring.datasource.url}")
    private String url;

    @Value("${spring.datasource.username}")
    private String username;

    @Value("${spring.datasource.password}")
    private String password;

    @AfterEach
    void dropSchema() {
        jdbc().execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE");
    }

    @Test
    void existingClaimIdBecomesOneClaimList() {
        migrate("32");
        JdbcTemplate jdbc = jdbc();
        long userId =
                jdbc.queryForObject(
                        "INSERT INTO "
                                + schema
                                + ".users (email, password_hash, nickname, created_at, updated_at)"
                                + " VALUES ('migration@ssafy.com', 'hash', 'a', now(), now())"
                                + " RETURNING id",
                        Long.class);
        long applicationId =
                jdbc.queryForObject(
                        "INSERT INTO "
                                + schema
                                + ".applications (user_id, company_name, job_title, created_at)"
                                + " VALUES (?, '○○전자', '백엔드 개발자', now()) RETURNING id",
                        Long.class,
                        userId);
        long withClaim = poolItem(jdbc, applicationId, "c3");
        long withoutClaim = poolItem(jdbc, applicationId, null);

        migrate("33");

        Map<Long, String> claimIds = new HashMap<>();
        jdbc.query(
                "SELECT id, claim_ids::text AS claim_ids FROM " + schema + ".question_pool_items",
                row -> {
                    claimIds.put(row.getLong("id"), row.getString("claim_ids"));
                });
        Map<Long, String> expected = new HashMap<>();
        expected.put(withClaim, "[\"c3\"]");
        expected.put(withoutClaim, null);
        assertThat(claimIds).containsExactlyInAnyOrderEntriesOf(expected);
        assertThat(
                        jdbc.queryForObject(
                                "SELECT count(*) FROM information_schema.columns WHERE"
                                        + " table_schema = ? AND table_name = 'question_pool_items'"
                                        + " AND column_name = 'claim_id'",
                                Integer.class,
                                schema))
                .isZero();
    }

    private long poolItem(JdbcTemplate jdbc, long applicationId, String claimId) {
        return jdbc.queryForObject(
                "INSERT INTO "
                        + schema
                        + ".question_pool_items (application_id, persona, content, criteria,"
                        + " claim_id, prompt_version, model_version, created_at)"
                        + " VALUES (?, 'DEVIL', '질문', '기준', ?, 'plan-v8', 'gms-test', now())"
                        + " RETURNING id",
                Long.class,
                applicationId,
                claimId);
    }

    private void migrate(String target) {
        Flyway.configure()
                .dataSource(url, username, password)
                .schemas(schema)
                .locations("classpath:db/migration")
                .target(target)
                .load()
                .migrate();
    }

    private JdbcTemplate jdbc() {
        return new JdbcTemplate(new DriverManagerDataSource(url, username, password));
    }
}
