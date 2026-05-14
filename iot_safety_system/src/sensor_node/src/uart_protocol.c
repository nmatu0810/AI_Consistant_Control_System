#include "uart_protocol.h"
#include "driver/uart.h"
#include <string.h>
#include <stdio.h>

#define UART_TX_PORT  UART_NUM_2   /* Pháº£i khá»›p vá»›i CommTask_Init() */

/* ------------------------------------------------------------------ */
static uint8_t xor_range(const char *start, const char *end)
{
    uint8_t r = 0;
    while (start < end) r ^= (uint8_t)(*start++);
    return r;
}

static char nibble_to_hex(uint8_t n)
{
    return (char)(n < 10 ? '0' + n : 'A' + n - 10);
}

/* ------------------------------------------------------------------ */

void uart_calc_checksum_str(const char *payload, char out[3])
{
    uint8_t xval = 0;
    const char *p = payload;
    while (*p != '\0' && *p != '*') xval ^= (uint8_t)(*p++);
    out[0] = nibble_to_hex((xval >> 4) & 0x0F);
    out[1] = nibble_to_hex(xval & 0x0F);
    out[2] = '\0';
}

/* ------------------------------------------------------------------ */

uint8_t uart_verify_checksum(const char *frame)
{
    if (frame == NULL) return 0;

    const char *star = frame;
    while (*star != '\0' && *star != '*') star++;
    if (*star != '*') return 0;

    uint8_t calculated = xor_range(frame, star);

    uint8_t received = 0;
    const char *p = star + 1;
    for (uint8_t i = 0; i < 2; i++) {
        char c = *p++;
        uint8_t nibble;
        if      (c >= '0' && c <= '9') nibble = (uint8_t)(c - '0');
        else if (c >= 'A' && c <= 'F') nibble = (uint8_t)(c - 'A' + 10);
        else if (c >= 'a' && c <= 'f') nibble = (uint8_t)(c - 'a' + 10);
        else return 0;
        received = (uint8_t)((received << 4) | nibble);
    }
    return (calculated == received) ? 1U : 0U;
}

/* ------------------------------------------------------------------ */

void uart_build_data_frame(char *buf, uint16_t len, const SensorState_t *s)
{
    char payload[UART_FRAME_MAX_LEN];
    snprintf(payload, sizeof(payload),
             "DATA:%.1f:%.1f:%u:%u:%u:%u:%u:%u",
             s->temperature, s->humidity,
             (unsigned)s->co2_ppm, (unsigned)s->light_raw,
             (unsigned)s->fan_duty, (unsigned)s->led_status,
             (unsigned)s->buzzer_status, (unsigned)s->mist_led_status);
    char cs[3];
    uart_calc_checksum_str(payload, cs);
    snprintf(buf, len, "%s*%s\n", payload, cs);
}

/* ------------------------------------------------------------------ */

void uart_build_ack_frame(char *buf, uint16_t len,
                          const char *action, const char *value)
{
    char payload[64];
    snprintf(payload, sizeof(payload), "ACK:%s:%s", action, value);
    char cs[3];
    uart_calc_checksum_str(payload, cs);
    snprintf(buf, len, "%s*%s\n", payload, cs);
}

/* ------------------------------------------------------------------ */
/* uart_poll_transmit â€” ghi chuá»—i qua UART_NUM_2.                     */
/* Thay tháº¿ polling thanh ghi USART2->SR/DR cá»§a ESP32 báº±ng            */
/* uart_write_bytes() cá»§a ESP-IDF â€” thread-safe khi dÃ¹ng dÆ°á»›i mutex.  */
/* ------------------------------------------------------------------ */
void uart_poll_transmit(const char *str, uint16_t len)
{
    uart_write_bytes(UART_TX_PORT, str, len);
}

/* ------------------------------------------------------------------ */

uint8_t uart_parse_cmd_frame(const char *frame,
                             char action[12], char value[12])
{
    if (frame == NULL)                   return 0;
    if (strncmp(frame, "CMD:", 4) != 0)  return 0;
    if (!uart_verify_checksum(frame))    return 0;

    const char *p = frame + 4;
    uint8_t i = 0;

    while (*p != ':' && *p != '\0' && *p != '*' && i < 11) action[i++] = *p++;
    action[i] = '\0';
    if (*p != ':') return 0;
    p++;

    i = 0;
    while (*p != '*' && *p != '\n' && *p != '\0' && i < 11) value[i++] = *p++;
    value[i] = '\0';

    return (action[0] != '\0' && value[0] != '\0') ? 1U : 0U;
}
