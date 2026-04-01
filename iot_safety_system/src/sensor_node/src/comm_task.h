#ifndef COMM_TASK_H
#define COMM_TASK_H

#include "FreeRTOS.h"
#include "task.h"
#include <stdint.h>

#define COMM_TASK_STACK_DEPTH   256U
#define COMM_TASK_PRIORITY      4U      /* Cao nhất — phản hồi lệnh Pi ngay lập tức */
#define COMM_RING_BUF_SIZE      256U    /* Bytes */

void CommTask_Init(void);
void CommTask_Run(void *pvParam);

/**
 * @brief Gọi từ HAL_UART_RxCpltCallback — đẩy byte vào ring buffer,
 *        nếu gặp '\n' thì notify CommTask qua vTaskNotifyGiveFromISR.
 * @param byte  Byte vừa nhận được từ UART2 RX interrupt.
 * @param pxHigherPriorityTaskWoken  Passed to portYIELD_FROM_ISR.
 */
void CommTask_ISR_PushByte(uint8_t byte,
                           BaseType_t *pxHigherPriorityTaskWoken);

#endif /* COMM_TASK_H */
