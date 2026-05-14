/* display_task.c — OLED đã bị loại bỏ khỏi thiết kế.
 * File này giữ lại skeleton rỗng để không làm hỏng build.
 * DisplayTask_Run không được tạo trong app_main(). */

#include "display_task.h"

void DisplayTask_Init(void) {}

void DisplayTask_Run(void *pvParam)
{
    (void)pvParam;
    vTaskDelete(NULL);  /* Task tự xóa ngay nếu vô tình được tạo */
}
