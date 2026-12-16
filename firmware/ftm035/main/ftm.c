// ESP-IDF 5.4.5, ESP32-S3. Standalone two-board experiment without IP traffic.
#include <stdio.h>
#include <inttypes.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "esp_event.h"
#include "esp_wifi.h"
#include "esp_netif.h"
#include "local.h"

#define CHANNEL 6
#define LINK BIT0
#define REPORT BIT1

#if !RESPONDER
static EventGroupHandle_t events;
static wifi_event_ftm_report_t result;

static void handle(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (id == WIFI_EVENT_STA_CONNECTED) {
        xEventGroupSetBits(events, LINK);
    } else if (id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(events, LINK);
    } else if (id == WIFI_EVENT_FTM_REPORT) {
        result = *(wifi_event_ftm_report_t *)data;
        xEventGroupSetBits(events, REPORT);
    }
}

static void measure(void)
{
    uint32_t seq = 0;
    while (true) {
        wifi_ap_record_t peer;
        if (!(xEventGroupGetBits(events) & LINK) || esp_wifi_sta_get_ap_info(&peer) != ESP_OK) {
            puts("FTM35 WAIT");
            esp_wifi_connect();
            vTaskDelay(pdMS_TO_TICKS(1500));
            continue;
        }
        wifi_ftm_initiator_cfg_t cfg = {
            .channel = peer.primary, .secondary_chan = peer.second,
            .frm_count = 32, .burst_period = 2, .use_get_report_api = true,
        };
        memcpy(cfg.resp_mac, peer.bssid, 6);
        ++seq;
        xEventGroupClearBits(events, REPORT);
        esp_err_t err = esp_wifi_ftm_initiate_session(&cfg);
        if (err != ESP_OK) {
            printf("FTM35 FAIL %" PRIu32 " %d\n", seq, err);
        } else if (!(xEventGroupWaitBits(events, REPORT, pdTRUE, pdTRUE,
                                         pdMS_TO_TICKS(6000)) & REPORT)) {
            esp_wifi_ftm_end_session();
            printf("FTM35 TIMEOUT %" PRIu32 "\n", seq);
            vTaskDelay(pdMS_TO_TICKS(1000));
            esp_wifi_ftm_get_report(NULL, 0);
        } else {
            wifi_event_ftm_report_t r = result;
            wifi_ftm_report_entry_t samples[32];
            unsigned n = r.ftm_report_num_entries, valid = 0;
            int sum = 0;
            if (n && n <= 32 && esp_wifi_ftm_get_report(samples, n) == ESP_OK) {
                for (unsigned i = 0; i < n; ++i) {
                    if (samples[i].rtt != UINT32_MAX) {
                        sum += samples[i].rssi;
                        ++valid;
                    }
                }
            } else {
                esp_wifi_ftm_get_report(NULL, 0);
            }
            if (r.status == FTM_STATUS_SUCCESS && valid && !memcmp(r.peer_mac, peer.bssid, 6)) {
                printf("FTM35 OK %" PRIu32 " %" PRIu32 " %" PRIu32 " %" PRIu32 " %u %u %d\n",
                       seq, r.dist_est, r.rtt_est, r.rtt_raw, valid, n, sum/(int)valid);
            } else {
                printf("FTM35 FAIL %" PRIu32 " %d\n", seq, (int)r.status);
            }
        }
        fflush(stdout);
        vTaskDelay(pdMS_TO_TICKS(300));
    }
}
#endif

void app_main(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    init.nvs_enable = 0;
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
#if RESPONDER
    wifi_config_t cfg = { .ap = {
        .ssid = TEST_SSID, .password = TEST_PSK, .channel = CHANNEL,
        .authmode = WIFI_AUTH_WPA2_PSK, .max_connection = 1, .ftm_responder = true,
    }};
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &cfg));
    ESP_ERROR_CHECK(esp_wifi_start());
    while (true) {
        puts("FTM35 RESPONDER");
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
#else
    events = xEventGroupCreate();
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, handle, NULL));
    wifi_config_t cfg = { .sta = {
        .ssid = TEST_SSID, .password = TEST_PSK, .channel = CHANNEL,
        .threshold.authmode = WIFI_AUTH_WPA2_PSK,
    }};
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &cfg));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    measure();
#endif
}
