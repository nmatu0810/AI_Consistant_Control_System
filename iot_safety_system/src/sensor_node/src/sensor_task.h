#ifndef SENSOR_TASK_H
#define SENSOR_TASK_H

#include "FreeRTOS.h"
#include "task.h"

#define SENSOR_TASK_STACK_DEPTH  512U   /* Words — lớn hơn do DHT22 bit-bang + I2C */
#define SENSOR_TASK_PRIORITY     2U

void SensorTask_Init(void);
void SensorTask_Run(void *pvParam);

#endif /* SENSOR_TASK_H */
