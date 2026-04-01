#include "stm32f4xx_hal.h"
#include "FreeRTOS.h"
#include "task.h"
#include "semphr.h"

#include "shared_types.h"
#include "sensor_task.h"
#include "comm_task.h"
#include "pid_task.h"
#include "display_task.h"
#include "logger_task.h"

/* ================================================================== */
/* Peripheral Handles                                                  */
/* ================================================================== */
UART_HandleTypeDef  huart2;
I2C_HandleTypeDef   hi2c1;
I2C_HandleTypeDef   hi2c2;
ADC_HandleTypeDef   hadc1;
TIM_HandleTypeDef   htim3;
IWDG_HandleTypeDef  hiwdg;

/* ================================================================== */
/* Shared Global State — bảo vệ bởi Mutex tương ứng                   */
/* ================================================================== */
SensorState_t  gSensorState  = { .temperature = 0, .fan_duty = 0, .led_status = 0 };
SystemConfig_t gSystemConfig = { .temp_setpoint = TEMP_SETPOINT_DEFAULT, .mode = 0 };

/* ================================================================== */
/* FreeRTOS Mutex Handles (Static)                                     */
/* ================================================================== */
SemaphoreHandle_t xSensorMutex;
SemaphoreHandle_t xConfigMutex;
SemaphoreHandle_t xUartTxMutex;

static StaticSemaphore_t s_sensor_mutex_buf;
static StaticSemaphore_t s_config_mutex_buf;
static StaticSemaphore_t s_uart_tx_mutex_buf;

/* ================================================================== */
/* FreeRTOS Task Storage (Static — không dùng heap)                   */
/* ================================================================== */
/* SensorTask */
static StackType_t  s_sensor_stack[SENSOR_TASK_STACK_DEPTH];
static StaticTask_t s_sensor_tcb;
/* CommTask */
static StackType_t  s_comm_stack[COMM_TASK_STACK_DEPTH];
static StaticTask_t s_comm_tcb;
/* PIDTask */
static StackType_t  s_pid_stack[PID_TASK_STACK_DEPTH];
static StaticTask_t s_pid_tcb;
/* DisplayTask */
static StackType_t  s_display_stack[DISPLAY_TASK_STACK_DEPTH];
static StaticTask_t s_display_tcb;
/* LoggerTask */
static StackType_t  s_logger_stack[LOGGER_TASK_STACK_DEPTH];
static StaticTask_t s_logger_tcb;

/* ================================================================== */
/* Prototype                                                           */
/* ================================================================== */
static void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_USART2_Init(void);
static void MX_I2C1_Init(void);
static void MX_I2C2_Init(void);
static void MX_ADC1_Init(void);
static void MX_TIM3_Init(void);
static void MX_IWDG_Init(void);

/* FreeRTOS static memory hooks — bắt buộc khi SUPPORT_DYNAMIC=0 */
void vApplicationGetIdleTaskMemory(StaticTask_t **ppxIdleTaskTCBBuffer,
                                   StackType_t  **ppxIdleTaskStackBuffer,
                                   uint32_t      *pulIdleTaskStackSize);
void vApplicationGetTimerTaskMemory(StaticTask_t **ppxTimerTaskTCBBuffer,
                                    StackType_t  **ppxTimerTaskStackBuffer,
                                    uint32_t      *pulTimerTaskStackSize);

/* ================================================================== */
/* main                                                                */
/* ================================================================== */
int main(void)
{
    HAL_Init();
    SystemClock_Config();

    MX_GPIO_Init();
    MX_USART2_Init();
    MX_I2C1_Init();
    MX_I2C2_Init();
    MX_ADC1_Init();
    MX_TIM3_Init();
    MX_IWDG_Init();

    /* Tạo Mutex tĩnh */
    xSensorMutex  = xSemaphoreCreateMutexStatic(&s_sensor_mutex_buf);
    xConfigMutex  = xSemaphoreCreateMutexStatic(&s_config_mutex_buf);
    xUartTxMutex  = xSemaphoreCreateMutexStatic(&s_uart_tx_mutex_buf);

    /* Tạo Task tĩnh */
    xTaskCreateStatic(SensorTask_Run,  "Sensor",  SENSOR_TASK_STACK_DEPTH,
                      NULL, SENSOR_TASK_PRIORITY,  s_sensor_stack,  &s_sensor_tcb);

    xTaskCreateStatic(CommTask_Run,    "Comm",    COMM_TASK_STACK_DEPTH,
                      NULL, COMM_TASK_PRIORITY,    s_comm_stack,    &s_comm_tcb);

    xTaskCreateStatic(PIDTask_Run,     "PID",     PID_TASK_STACK_DEPTH,
                      NULL, PID_TASK_PRIORITY,     s_pid_stack,     &s_pid_tcb);

    xTaskCreateStatic(DisplayTask_Run, "Display", DISPLAY_TASK_STACK_DEPTH,
                      NULL, DISPLAY_TASK_PRIORITY, s_display_stack, &s_display_tcb);

    xTaskCreateStatic(LoggerTask_Run,  "Logger",  LOGGER_TASK_STACK_DEPTH,
                      NULL, LOGGER_TASK_PRIORITY,  s_logger_stack,  &s_logger_tcb);

    vTaskStartScheduler();

    /* Không bao giờ chạy đến đây */
    for (;;) {}
}

/* ================================================================== */
/* Clock: HSE 8MHz → PLL → SYSCLK 168MHz                              */
/* ================================================================== */
static void SystemClock_Config(void)
{
    RCC_OscInitTypeDef osc = {0};
    osc.OscillatorType = RCC_OSCILLATORTYPE_HSE | RCC_OSCILLATORTYPE_LSI;
    osc.HSEState       = RCC_HSE_ON;
    osc.LSIState       = RCC_LSI_ON;
    osc.PLL.PLLState   = RCC_PLL_ON;
    osc.PLL.PLLSource  = RCC_PLLSOURCE_HSE;
    osc.PLL.PLLM       = 8;
    osc.PLL.PLLN       = 336;
    osc.PLL.PLLP       = RCC_PLLP_DIV2;  /* SYSCLK = 168MHz */
    osc.PLL.PLLQ       = 7;
    HAL_RCC_OscConfig(&osc);

    RCC_ClkInitTypeDef clk = {0};
    clk.ClockType      = RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_HCLK
                       | RCC_CLOCKTYPE_PCLK1  | RCC_CLOCKTYPE_PCLK2;
    clk.SYSCLKSource   = RCC_SYSCLKSOURCE_PLLCLK;
    clk.AHBCLKDivider  = RCC_SYSCLK_DIV1;   /* AHB  = 168MHz */
    clk.APB1CLKDivider = RCC_HCLK_DIV4;     /* APB1 =  42MHz */
    clk.APB2CLKDivider = RCC_HCLK_DIV2;     /* APB2 =  84MHz */
    HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_5);
}

/* ================================================================== */
/* GPIO                                                                */
/* ================================================================== */
static void MX_GPIO_Init(void)
{
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOD_CLK_ENABLE();

    GPIO_InitTypeDef g = {0};

    /* PA4: DHT22 — bắt đầu là output HIGH */
    g.Pin   = GPIO_PIN_4;
    g.Mode  = GPIO_MODE_OUTPUT_PP;
    g.Pull  = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIOA, &g);
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_4, GPIO_PIN_SET);

    /* PD0: Relay OUTPUT */
    g.Pin  = GPIO_PIN_0;
    g.Mode = GPIO_MODE_OUTPUT_PP;
    g.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(GPIOD, &g);
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_0, GPIO_PIN_RESET);
}

/* ================================================================== */
/* USART2: PA2=TX, PA3=RX, 115200 baud                                */
/* ================================================================== */
static void MX_USART2_Init(void)
{
    __HAL_RCC_USART2_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();

    GPIO_InitTypeDef g = {0};
    g.Pin       = GPIO_PIN_2 | GPIO_PIN_3;
    g.Mode      = GPIO_MODE_AF_PP;
    g.Pull      = GPIO_NOPULL;
    g.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    g.Alternate = GPIO_AF7_USART2;
    HAL_GPIO_Init(GPIOA, &g);

    huart2.Instance          = USART2;
    huart2.Init.BaudRate     = 115200;
    huart2.Init.WordLength   = UART_WORDLENGTH_8B;
    huart2.Init.StopBits     = UART_STOPBITS_1;
    huart2.Init.Parity       = UART_PARITY_NONE;
    huart2.Init.Mode         = UART_MODE_TX_RX;
    huart2.Init.HwFlowCtl    = UART_HWCONTROL_NONE;
    huart2.Init.OverSampling = UART_OVERSAMPLING_16;
    HAL_UART_Init(&huart2);

    HAL_NVIC_SetPriority(USART2_IRQn, 5, 0);
    HAL_NVIC_EnableIRQ(USART2_IRQn);
}

/* ================================================================== */
/* I2C1: PB6=SCL, PB7=SDA — CCS811, 100kHz                           */
/* ================================================================== */
static void MX_I2C1_Init(void)
{
    __HAL_RCC_I2C1_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();

    GPIO_InitTypeDef g = {0};
    g.Pin       = GPIO_PIN_6 | GPIO_PIN_7;
    g.Mode      = GPIO_MODE_AF_OD;
    g.Pull      = GPIO_NOPULL;
    g.Speed     = GPIO_SPEED_FREQ_LOW;
    g.Alternate = GPIO_AF4_I2C1;
    HAL_GPIO_Init(GPIOB, &g);

    hi2c1.Instance             = I2C1;
    hi2c1.Init.ClockSpeed      = 100000;
    hi2c1.Init.DutyCycle       = I2C_DUTYCYCLE_2;
    hi2c1.Init.OwnAddress1     = 0;
    hi2c1.Init.AddressingMode  = I2C_ADDRESSINGMODE_7BIT;
    hi2c1.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
    hi2c1.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
    hi2c1.Init.NoStretchMode   = I2C_NOSTRETCH_DISABLE;
    HAL_I2C_Init(&hi2c1);
}

/* ================================================================== */
/* I2C2: PB10=SCL, PB11=SDA — SSD1306 OLED, 400kHz                   */
/* ================================================================== */
static void MX_I2C2_Init(void)
{
    __HAL_RCC_I2C2_CLK_ENABLE();

    GPIO_InitTypeDef g = {0};
    g.Pin       = GPIO_PIN_10 | GPIO_PIN_11;
    g.Mode      = GPIO_MODE_AF_OD;
    g.Pull      = GPIO_NOPULL;
    g.Speed     = GPIO_SPEED_FREQ_HIGH;
    g.Alternate = GPIO_AF4_I2C2;
    HAL_GPIO_Init(GPIOB, &g);

    hi2c2.Instance             = I2C2;
    hi2c2.Init.ClockSpeed      = 400000;
    hi2c2.Init.DutyCycle       = I2C_DUTYCYCLE_2;
    hi2c2.Init.OwnAddress1     = 0;
    hi2c2.Init.AddressingMode  = I2C_ADDRESSINGMODE_7BIT;
    hi2c2.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
    hi2c2.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
    hi2c2.Init.NoStretchMode   = I2C_NOSTRETCH_DISABLE;
    HAL_I2C_Init(&hi2c2);
}

/* ================================================================== */
/* ADC1 CH1: PA1 — LDR, 12-bit, polling                              */
/* ================================================================== */
static void MX_ADC1_Init(void)
{
    __HAL_RCC_ADC1_CLK_ENABLE();

    GPIO_InitTypeDef g = {0};
    g.Pin  = GPIO_PIN_1;
    g.Mode = GPIO_MODE_ANALOG;
    g.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(GPIOA, &g);

    hadc1.Instance                   = ADC1;
    hadc1.Init.ClockPrescaler        = ADC_CLOCK_SYNC_PCLK_DIV4;
    hadc1.Init.Resolution            = ADC_RESOLUTION_12B;
    hadc1.Init.ScanConvMode          = DISABLE;
    hadc1.Init.ContinuousConvMode    = DISABLE;
    hadc1.Init.DiscontinuousConvMode = DISABLE;
    hadc1.Init.DataAlign             = ADC_DATAALIGN_RIGHT;
    hadc1.Init.NbrOfConversion       = 1;
    HAL_ADC_Init(&hadc1);

    ADC_ChannelConfTypeDef ch = {0};
    ch.Channel      = ADC_CHANNEL_1;
    ch.Rank         = 1;
    ch.SamplingTime = ADC_SAMPLETIME_56CYCLES;
    HAL_ADC_ConfigChannel(&hadc1, &ch);
}

/* ================================================================== */
/* TIM3 CH1: PA6 — PWM 25kHz cho quạt                                 */
/* TIM3 clock = APB1*2 = 84MHz                                        */
/* PSC=0, ARR=3359 → freq = 84MHz/3360 = 25kHz                       */
/* ================================================================== */
static void MX_TIM3_Init(void)
{
    __HAL_RCC_TIM3_CLK_ENABLE();

    GPIO_InitTypeDef g = {0};
    g.Pin       = GPIO_PIN_6;
    g.Mode      = GPIO_MODE_AF_PP;
    g.Pull      = GPIO_NOPULL;
    g.Speed     = GPIO_SPEED_FREQ_LOW;
    g.Alternate = GPIO_AF2_TIM3;
    HAL_GPIO_Init(GPIOA, &g);

    htim3.Instance               = TIM3;
    htim3.Init.Prescaler         = 0;
    htim3.Init.CounterMode       = TIM_COUNTERMODE_UP;
    htim3.Init.Period            = PWM_MAX_CCR;   /* 3359 */
    htim3.Init.ClockDivision     = TIM_CLOCKDIVISION_DIV1;
    htim3.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_ENABLE;
    HAL_TIM_PWM_Init(&htim3);

    TIM_OC_InitTypeDef oc = {0};
    oc.OCMode     = TIM_OCMODE_PWM1;
    oc.Pulse      = 0;
    oc.OCPolarity = TIM_OCPOLARITY_HIGH;
    oc.OCFastMode = TIM_OCFAST_DISABLE;
    HAL_TIM_PWM_ConfigChannel(&htim3, &oc, TIM_CHANNEL_1);
}

/* ================================================================== */
/* IWDG: LSI ~32kHz, PSC/256 → 125Hz, Reload=624 → timeout=5s        */
/* ================================================================== */
static void MX_IWDG_Init(void)
{
    hiwdg.Instance       = IWDG;
    hiwdg.Init.Prescaler = IWDG_PRESCALER_256;
    hiwdg.Init.Reload    = 624;   /* 624/125 = 4.99s ≈ 5s */
    HAL_IWDG_Init(&hiwdg);
}

/* ================================================================== */
/* USART2 IRQ Handler                                                  */
/* ================================================================== */
void USART2_IRQHandler(void)
{
    HAL_UART_IRQHandler(&huart2);
}

/* ================================================================== */
/* FreeRTOS Static Memory Hooks                                        */
/* ================================================================== */
static StaticTask_t s_idle_tcb;
static StackType_t  s_idle_stack[configMINIMAL_STACK_SIZE];

void vApplicationGetIdleTaskMemory(StaticTask_t **ppxIdleTaskTCBBuffer,
                                   StackType_t  **ppxIdleTaskStackBuffer,
                                   uint32_t      *pulIdleTaskStackSize)
{
    *ppxIdleTaskTCBBuffer   = &s_idle_tcb;
    *ppxIdleTaskStackBuffer = s_idle_stack;
    *pulIdleTaskStackSize   = configMINIMAL_STACK_SIZE;
}

static StaticTask_t s_timer_tcb;
static StackType_t  s_timer_stack[configTIMER_TASK_STACK_DEPTH];

void vApplicationGetTimerTaskMemory(StaticTask_t **ppxTimerTaskTCBBuffer,
                                    StackType_t  **ppxTimerTaskStackBuffer,
                                    uint32_t      *pulTimerTaskStackSize)
{
    *ppxTimerTaskTCBBuffer   = &s_timer_tcb;
    *ppxTimerTaskStackBuffer = s_timer_stack;
    *pulTimerTaskStackSize   = configTIMER_TASK_STACK_DEPTH;
}

/* ================================================================== */
/* Stack overflow hook — reset về trạng thái an toàn                  */
/* ================================================================== */
void vApplicationStackOverflowHook(TaskHandle_t xTask, char *pcTaskName)
{
    (void)xTask; (void)pcTaskName;
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_0, GPIO_PIN_RESET); /* Tắt Relay */
    __HAL_TIM_SET_COMPARE(&htim3, TIM_CHANNEL_1, 0);      /* Dừng quạt */
    NVIC_SystemReset();
}
