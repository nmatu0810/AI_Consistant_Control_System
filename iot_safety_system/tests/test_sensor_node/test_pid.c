/**
 * test_pid.c — Unit tests cho STM32 (Unity framework qua PlatformIO)
 *
 * Lệnh chạy: pio test -e disco_f407vg
 *
 * Chiến lược: Test logic thuần túy (PID math, checksum)
 * mà không gọi bất kỳ HAL function hay ngoại vi nào.
 */
#include "unity.h"
#include <string.h>
#include <math.h>

/* ================================================================== */
/* Stub các symbol cần thiết để link (không dùng thật trong test)     */
/* ================================================================== */
#include "shared_types.h"
#include "uart_protocol.h"

/* ================================================================== */
/* Hàm PID tách ra khỏi FreeRTOS — test độc lập                      */
/* ================================================================== */

typedef struct {
    float kp, ki, kd, dt;
    float integral;
    float prev_error;
} PIDState_t;

static float pid_compute(PIDState_t *s, float setpoint, float measured)
{
    float error   = setpoint - measured;
    float deriv   = (error - s->prev_error) / s->dt;
    s->integral  += error * s->dt;

    float output_raw = s->kp * error + s->ki * s->integral + s->kd * deriv;

    float output;
    if (output_raw > 100.0f) {
        output       = 100.0f;
        s->integral -= error * s->dt;   /* Anti-windup rollback */
    } else if (output_raw < 0.0f) {
        output       = 0.0f;
        s->integral -= error * s->dt;
    } else {
        output = output_raw;
    }

    s->prev_error = error;
    return output;
}

/* ================================================================== */
/* PID Tests                                                           */
/* ================================================================== */

void test_pid_zero_error_zero_output(void)
{
    PIDState_t s = {.kp=2.0f, .ki=0.5f, .kd=0.1f, .dt=0.5f,
                    .integral=0.0f, .prev_error=0.0f};
    float out = pid_compute(&s, 28.0f, 28.0f);
    TEST_ASSERT_FLOAT_WITHIN(0.01f, 0.0f, out);
}

void test_pid_positive_error_positive_output(void)
{
    PIDState_t s = {.kp=2.0f, .ki=0.0f, .kd=0.0f, .dt=0.5f,
                    .integral=0.0f, .prev_error=0.0f};
    /* Error = 5.0 → output_raw = Kp * 5.0 = 10.0 */
    float out = pid_compute(&s, 33.0f, 28.0f);
    TEST_ASSERT_FLOAT_WITHIN(0.01f, 10.0f, out);
}

void test_pid_output_clamped_at_100(void)
{
    PIDState_t s = {.kp=100.0f, .ki=0.0f, .kd=0.0f, .dt=0.5f,
                    .integral=0.0f, .prev_error=0.0f};
    /* Error = 10.0 → output_raw = 1000 → clamped = 100 */
    float out = pid_compute(&s, 38.0f, 28.0f);
    TEST_ASSERT_FLOAT_WITHIN(0.01f, 100.0f, out);
}

void test_pid_output_clamped_at_0(void)
{
    PIDState_t s = {.kp=2.0f, .ki=0.0f, .kd=0.0f, .dt=0.5f,
                    .integral=0.0f, .prev_error=0.0f};
    /* Error = -10.0 → output_raw = -20 → clamped = 0 */
    float out = pid_compute(&s, 18.0f, 28.0f);
    TEST_ASSERT_FLOAT_WITHIN(0.01f, 0.0f, out);
}

void test_pid_antiwindup_integral_not_growing_at_max(void)
{
    PIDState_t s = {.kp=50.0f, .ki=1.0f, .kd=0.0f, .dt=0.5f,
                    .integral=0.0f, .prev_error=0.0f};
    float prev_integral;
    /* Chạy nhiều lần khi output bão hòa — integral không được tăng */
    for (int i = 0; i < 10; i++) {
        prev_integral = s.integral;
        pid_compute(&s, 38.0f, 28.0f);  /* Error = 10, output luôn = 100 */
    }
    /* integral sau 10 lần bão hòa không được lớn hơn nhiều so với lần đầu */
    TEST_ASSERT_FLOAT_WITHIN(1.0f, prev_integral, s.integral);
}

/* ================================================================== */
/* Checksum Tests                                                      */
/* ================================================================== */

void test_checksum_valid_data_frame(void)
{
    /* Tính checksum thủ công và kiểm tra verify trả về 1 */
    char payload[] = "DATA:25.3:60.1:412:2048:75:1";
    char frame[64];

    /* Tính XOR */
    uint8_t xval = 0;
    for (const char *p = payload; *p; p++) xval ^= (uint8_t)(*p);

    snprintf(frame, sizeof(frame), "%s*%02X\n", payload, xval);
    TEST_ASSERT_EQUAL_UINT8(1, uart_verify_checksum(frame));
}

void test_checksum_tampered_frame_fails(void)
{
    TEST_ASSERT_EQUAL_UINT8(0,
        uart_verify_checksum("DATA:25.3:60.1:412:2048:75:1*FF\n"));
}

void test_checksum_missing_star_fails(void)
{
    TEST_ASSERT_EQUAL_UINT8(0,
        uart_verify_checksum("DATA:25.3:60.1:412:2048:75:1\n"));
}

void test_checksum_null_input_fails(void)
{
    TEST_ASSERT_EQUAL_UINT8(0, uart_verify_checksum(NULL));
}

void test_checksum_invalid_hex_chars_fails(void)
{
    TEST_ASSERT_EQUAL_UINT8(0,
        uart_verify_checksum("DATA:25.3*ZZ\n"));
}

void test_checksum_valid_ack_frame(void)
{
    char payload[] = "ACK:SET_FAN:80";
    uint8_t xval = 0;
    for (const char *p = payload; *p; p++) xval ^= (uint8_t)(*p);

    char frame[64];
    snprintf(frame, sizeof(frame), "%s*%02X\n", payload, xval);
    TEST_ASSERT_EQUAL_UINT8(1, uart_verify_checksum(frame));
}

/* ================================================================== */
/* uart_parse_cmd_frame Tests                                          */
/* ================================================================== */

void test_parse_valid_cmd_set_fan(void)
{
    char payload[] = "CMD:SET_FAN:80";
    uint8_t xval = 0;
    for (const char *p = payload; *p; p++) xval ^= (uint8_t)(*p);

    char frame[64];
    snprintf(frame, sizeof(frame), "%s*%02X\n", payload, xval);

    char action[12], value[12];
    TEST_ASSERT_EQUAL_UINT8(1, uart_parse_cmd_frame(frame, action, value));
    TEST_ASSERT_EQUAL_STRING("SET_FAN", action);
    TEST_ASSERT_EQUAL_STRING("80", value);
}

void test_parse_bad_checksum_returns_0(void)
{
    char action[12], value[12];
    TEST_ASSERT_EQUAL_UINT8(0,
        uart_parse_cmd_frame("CMD:SET_FAN:80*FF\n", action, value));
}

void test_parse_wrong_header_returns_0(void)
{
    char action[12], value[12];
    TEST_ASSERT_EQUAL_UINT8(0,
        uart_parse_cmd_frame("DATA:SET_FAN:80*00\n", action, value));
}

/* ================================================================== */
/* Unity setUp / tearDown / main                                       */
/* ================================================================== */

void setUp(void)    {}
void tearDown(void) {}

int main(void)
{
    UNITY_BEGIN();

    /* PID tests */
    RUN_TEST(test_pid_zero_error_zero_output);
    RUN_TEST(test_pid_positive_error_positive_output);
    RUN_TEST(test_pid_output_clamped_at_100);
    RUN_TEST(test_pid_output_clamped_at_0);
    RUN_TEST(test_pid_antiwindup_integral_not_growing_at_max);

    /* Checksum tests */
    RUN_TEST(test_checksum_valid_data_frame);
    RUN_TEST(test_checksum_tampered_frame_fails);
    RUN_TEST(test_checksum_missing_star_fails);
    RUN_TEST(test_checksum_null_input_fails);
    RUN_TEST(test_checksum_invalid_hex_chars_fails);
    RUN_TEST(test_checksum_valid_ack_frame);

    /* Parse CMD tests */
    RUN_TEST(test_parse_valid_cmd_set_fan);
    RUN_TEST(test_parse_bad_checksum_returns_0);
    RUN_TEST(test_parse_wrong_header_returns_0);

    return UNITY_END();
}
