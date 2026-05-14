#ifndef LOGGER_TASK_H
#define LOGGER_TASK_H

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define LOGGER_TASK_STACK_DEPTH     256U
#define LOGGER_TASK_PRIORITY        2U
#define LOGGER_PERIOD_MS            2000U

void LoggerTask_Init(void);
void LoggerTask_Run(void *pvParam);

#endif /* LOGGER_TASK_H */
