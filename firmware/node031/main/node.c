// SPDX-License-Identifier: Apache-2.0
// ESP32-S3 LLTF and gain settings adapted from Espressif csi_recv_router
// (c) 2026 Espressif Systems (Shanghai) CO LTD, Apache-2.0.
#include <string.h>
#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/event_groups.h"
#include <esp_log.h>
#include <esp_wifi.h>
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_rom_crc.h"
#include "esp_csi_gain_ctrl.h"
#include "nvs_flash.h"
#include "lwip/sockets.h"
#include "mbedtls/gcm.h"
#include "mbedtls/md.h"
#include "local.h"

#define PORT 49331
#define CONNECTED BIT0
static const uint8_t key[32] = PFI_KEY;
static QueueHandle_t latest;
static EventGroupHandle_t wifi_events;
static uint8_t ap[6];
static uint8_t boot[8];

// ESP32-S3 is little endian. The host checks the exact layout before parsing.
typedef struct __attribute__((packed)) {
    uint32_t sequence;
    uint32_t rx_us;
    int8_t rssi;
    uint8_t invalid;
    int16_t iq[128];
} sample_t;
_Static_assert(sizeof(sample_t) == 266, "wire size");

typedef struct {
    uint32_t rx_us;
    int64_t captured;
    int8_t rssi;
    uint8_t invalid, agc;
    int8_t fft;
    int8_t iq[128];
} raw_t;

static void capture(void *arg, wifi_csi_info_t *info)
{
    if (!info || !info->buf || info->len != 128 || memcmp(info->mac, ap, 6)) return;
    const wifi_pkt_rx_ctrl_t *rx = &info->rx_ctrl;
    if (rx->cwb || rx->secondary_channel || rx->sig_mode > 1 || rx->rssi > 0) return;
    raw_t raw = {.rx_us = rx->timestamp, .captured = esp_timer_get_time(),
                 .rssi = rx->rssi, .invalid = info->first_word_invalid};
    esp_csi_gain_ctrl_get_rx_gain(rx, &raw.agc, &raw.fft);
    memcpy(raw.iq, info->buf, sizeof(raw.iq));
    xQueueOverwrite(latest, &raw);
}

static void convert(const raw_t *raw, sample_t *sample)
{
    static unsigned count;
    float gain = 1.0f;
    if (count < 100) {
        esp_csi_gain_ctrl_record_rx_gain(raw->agc, raw->fft);
    } else if (count == 100) {
        uint8_t a;
        int8_t f;
        esp_csi_gain_ctrl_get_rx_gain_baseline(&a, &f);
    }
    count++;
    esp_csi_gain_ctrl_get_gain_compensation(&gain, raw->agc, raw->fft);
    sample->rx_us = raw->rx_us;
    sample->rssi = raw->rssi;
    sample->invalid = raw->invalid;
    for (int i = 0; i < 128; ++i) {
        float v = gain * raw->iq[i];
        sample->iq[i] = v > 32767 ? 32767 : v < -32768 ? -32768 : (int16_t)v;
    }
}

static void network(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(wifi_events, CONNECTED);
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        xEventGroupSetBits(wifi_events, CONNECTED);
    }
}

static bool authenticated(const uint8_t *q)
{
    uint8_t mac[32];
    if (memcmp(q, "PFQ1", 4) ||
        mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
                        key, sizeof(key), q, 16, mac)) return false;
    volatile unsigned diff = 0;
    for (int i = 0; i < 16; ++i) diff |= q[16+i] ^ mac[i];
    return diff == 0;
}

// Only the paired PC can read the local address from this UART bootstrap line.
static void pairing(mbedtls_gcm_context *gcm, esp_netif_t *sta)
{
    esp_netif_ip_info_t ip;
    uint8_t out[12+4+16];
    if (esp_netif_get_ip_info(sta, &ip) != ESP_OK || !ip.ip.addr) return;
    esp_fill_random(out, 12);
    if (mbedtls_gcm_crypt_and_tag(gcm, MBEDTLS_GCM_ENCRYPT, 4, out, 12,
            (const uint8_t *)"PAIR", 4, (const uint8_t *)&ip.ip.addr, out+12, 16, out+16)) return;
    printf("PFI_PAIR ");
    for (int i = 0; i < sizeof(out); ++i) printf("%02x", out[i]);
    printf("\n");
}

static void serve(void *arg)
{
    esp_netif_t *sta = arg;
    mbedtls_gcm_context gcm;
    mbedtls_gcm_init(&gcm);
    if (mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, key, 256)) abort();
    int sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    struct sockaddr_in local = {.sin_family=AF_INET, .sin_port=htons(PORT),
                                .sin_addr.s_addr=htonl(INADDR_ANY)};
    if (sock < 0 || bind(sock, (struct sockaddr *)&local, sizeof(local))) abort();
    struct timeval tv = {.tv_usec = 250000};
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    uint32_t seq = 0;
    int64_t last_pair = -3000000, last_tx = -20000;
    bool ready = false;
    while (1) {
        if (!(xEventGroupGetBits(wifi_events) & CONNECTED)) {
            if (ready) esp_wifi_set_csi(false);
            ready = false;
            xEventGroupWaitBits(wifi_events, CONNECTED, pdFALSE, pdFALSE, portMAX_DELAY);
        }
        if (!ready) {
            wifi_ap_record_t station;
            if (esp_wifi_sta_get_ap_info(&station) != ESP_OK) {
                vTaskDelay(pdMS_TO_TICKS(250));
                continue;
            }
            memcpy(ap, station.bssid, 6);
            xQueueReset(latest);
            ESP_ERROR_CHECK(esp_wifi_set_csi(true));
            ready = true;
        }
        int64_t now = esp_timer_get_time();
        if (now-last_pair >= 3000000) {
            pairing(&gcm, sta);
            last_pair = now;
        }
        struct sockaddr_in from;
        socklen_t len = sizeof(from);
        uint8_t q[33];
        int n = recvfrom(sock, q, sizeof(q), 0, (struct sockaddr *)&from, &len);
        if (n != 32 || !authenticated(q)) continue;
        now = esp_timer_get_time();
        if (now-last_tx < 20000) continue;
        raw_t raw;
        if (xQueueReceive(latest, &raw, pdMS_TO_TICKS(8)) != pdTRUE ||
            now - raw.captured > 150000) continue;
        sample_t sample = {.sequence = seq++};
        convert(&raw, &sample);
        // Request nonce binds each encrypted reply to one outstanding host poll.
        uint8_t reply[16+12+sizeof(sample)+16];
        memcpy(reply, "PFR1", 4);
        memcpy(reply+4, q+4, 12);
        memcpy(reply+16, boot, 8);
        memcpy(reply+24, &sample.sequence, 4);
        if (mbedtls_gcm_crypt_and_tag(&gcm, MBEDTLS_GCM_ENCRYPT, sizeof(sample),
                reply+16, 12, reply, 16, (const uint8_t *)&sample, reply+28,
                16, reply+28+sizeof(sample))) continue;
        last_tx = now;
        if (sendto(sock, reply, sizeof(reply), 0, (struct sockaddr *)&from, len) == sizeof(reply)) {
            printf("PFI_TX %lu %08lx\n", (unsigned long)sample.sequence,
                   (unsigned long)esp_rom_crc32_le(0, (const uint8_t *)&sample, sizeof(sample)));
        }
    }
}

void app_main(void)
{
    esp_log_level_set("*", ESP_LOG_NONE);
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    latest = xQueueCreate(1, sizeof(raw_t));
    wifi_events = xEventGroupCreate();
    esp_netif_t *sta = esp_netif_create_default_wifi_sta();
    if (!sta || !latest || !wifi_events) abort();
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, network, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, network, NULL));
    wifi_config_t wifi = {.sta = {.ssid=PFI_SSID, .password=PFI_PASSWORD}};
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    esp_fill_random(boot, sizeof(boot));
    wifi_csi_config_t csi = {.lltf_en=true, .ltf_merge_en=true, .channel_filter_en=true,
                             .manu_scale=true, .shift=1};
    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&csi));
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(capture, NULL));
    if (xTaskCreate(serve, "pfi_udp", 6144, sta, 4, NULL) != pdPASS) abort();
}
