#ifndef DISPLAY_TASK_H
#define DISPLAY_TASK_H

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define DISPLAY_TASK_STACK_DEPTH    256U
#define DISPLAY_TASK_PRIORITY       1U      /* Thấp nhất — delay màn hình không ảnh hưởng safety */
#define DISPLAY_PERIOD_MS           2000U

void DisplayTask_Init(void);
void DisplayTask_Run(void *pvParam);

#endif /* DISPLAY_TASK_H */
