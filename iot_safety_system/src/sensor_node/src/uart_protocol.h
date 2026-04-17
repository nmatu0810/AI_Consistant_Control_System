#ifndef UART_PROTOCOL_H
#define UART_PROTOCOL_H

#include <stdint.h>
#include "shared_types.h"

/**
 * @brief Xác minh XOR checksum của frame UART.
 *        XOR tất cả byte từ đầu đến trước dấu '*', so với 2 ký tự hex sau '*'.
 * @param frame  Chuỗi null-terminated chứa frame đầy đủ.
 * @return 1 nếu hợp lệ, 0 nếu lỗi format hoặc checksum sai.
 */
uint8_t uart_verify_checksum(const char *frame);

/**
 * @brief Tính XOR của chuỗi và điền vào out[2] dạng ASCII hex viết hoa.
 *        out phải có ít nhất 3 byte (2 hex + null).
 */
void uart_calc_checksum_str(const char *payload, char out[3]);

/**
 * @brief Đóng gói frame DATA từ SensorState.
 *        Format: DATA:<T>:<H>:<CO2>:<L>:<FAN>:<LED>*<XOR>\n
 * @param buf  Buffer đầu ra.
 * @param len  Kích thước buffer (>= UART_FRAME_MAX_LEN).
 * @param s    Con trỏ tới SensorState đã copy ra local (không cần giữ mutex).
 */
void uart_build_data_frame(char *buf, uint16_t len, const SensorState_t *s);

/**
 * @brief Đóng gói frame ACK phản hồi CMD nhận được.
 *        Format: ACK:<ACTION>:<VALUE>*<XOR>\n
 */
void uart_build_ack_frame(char *buf, uint16_t len,
                          const char *action, const char *value);

/**
 * @brief Parse frame CMD nhận từ Pi.
 *        Điền action (tối đa 12 byte) và value (tối đa 12 byte).
 * @return 1 nếu parse thành công, 0 nếu lỗi.
 */
uint8_t uart_parse_cmd_frame(const char *frame,
                             char action[12], char value[12]);

/**
 * @brief Gửi chuỗi qua USART2 bằng polling trực tiếp thanh ghi TXE/TC.
 *        Bypass HAL state machine — an toàn khi dùng song song với RX interrupt.
 */
void uart_poll_transmit(const char *str, uint16_t len);

#endif /* UART_PROTOCOL_H */
