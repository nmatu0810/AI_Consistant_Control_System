#ifndef SHARED_TYPES_H
#define SHARED_TYPES_H

#include <stdint.h>

/* ------------------------------------------------------------------ */
/* Dữ liệu cảm biến — SensorTask ghi, các task khác đọc               */
/* Bảo vệ bởi xSensorMutex                                            */
/* ------------------------------------------------------------------ */
typedef struct {
    float    temperature;     /* °C — DHT22 */
    float    humidity;        /* %RH — DHT22 */
    uint16_t co2_ppm;         /* ppm — CCS811, range 400-8192 */
    uint16_t light_raw;       /* 0-4095 — ADC1 CH1, LDR thô */
    uint8_t  fan_duty;        /* 0-100 — % PWM hiện tại */
    uint8_t  led_status;      /* 0=off, 1=on — trạng thái Relay đèn chính (GPIO23) */
    uint8_t  buzzer_status;   /* 0=off, 1=on — còi báo (GPIO19) */
    uint8_t  mist_led_status; /* 0=off, 1=on — LED xanh giả lập phun sương (GPIO5) */
} SensorState_t;

/* ------------------------------------------------------------------ */
/* Cấu hình PID — CommTask ghi, PIDTask đọc                            */
/* Bảo vệ bởi xConfigMutex                                            */
/* ------------------------------------------------------------------ */
typedef struct {
    float   temp_setpoint;  /* Nhiệt độ mục tiêu (°C) */
    uint8_t mode;           /* 0 = AUTO (Pi điều khiển), 1 = MANUAL */
} SystemConfig_t;

/* ------------------------------------------------------------------ */
/* Hằng số hệ thống                                                    */
/* ------------------------------------------------------------------ */
#define TEMP_SETPOINT_DEFAULT   28.0f
#define PWM_MAX_DUTY            1023U   /* LEDC 10-bit resolution (0-1023), 25kHz */
#define UART_FRAME_MAX_LEN      128U

#endif /* SHARED_TYPES_H */
