#ifndef COMM_TASK_H
#define COMM_TASK_H

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <stdint.h>

#define COMM_TASK_STACK_DEPTH   256U
#define COMM_TASK_PRIORITY      4U      /* Cao nhất — phản hồi lệnh Pi ngay lập tức */
#define COMM_RING_BUF_SIZE      256U    /* Bytes — RX ring buffer của UART driver */

void CommTask_Init(void);
void CommTask_Run(void *pvParam);

#endif /* COMM_TASK_H */
