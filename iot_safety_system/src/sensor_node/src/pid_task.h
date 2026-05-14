#ifndef PID_TASK_H
#define PID_TASK_H

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define PID_TASK_STACK_DEPTH    256U
#define PID_TASK_PRIORITY       3U
#define PID_PERIOD_MS           500U    /* Chu kỳ tuyệt đối: vTaskDelayUntil */

/* Hằng số PID — chỉnh theo phần cứng thực tế */
#define PID_KP   2.0f
#define PID_KI   0.5f
#define PID_KD   0.1f
#define PID_DT   (PID_PERIOD_MS / 1000.0f)   /* Delta time tính bằng giây */

void PIDTask_Init(void);
void PIDTask_Run(void *pvParam);

#endif /* PID_TASK_H */
