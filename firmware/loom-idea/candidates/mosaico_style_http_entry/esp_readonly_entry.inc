/* Adapt the existing STA HTTP GET/HEAD route. No additional service, hotspot,
 * remote command, auth state, secret fields or runtime settings are created. */
#include "esp_http_server.h"
#include "lwip/sockets.h"
#include "http_entry.inc"

static esp_err_t l619_send_readonly(httpd_req_t *req,uint32_t address_in_network_order,
                                    bool exact_https_listener_ready) {
    if(!req || req->content_len ||
       httpd_req_get_hdr_value_len(req,"Transfer-Encoding"))
        return req ? httpd_resp_send_err(req,HTTPD_400_BAD_REQUEST,NULL) : ESP_ERR_INVALID_ARG;
    l619_method m=L619_OTHER;
    if(req->method==HTTP_GET) m=L619_GET;
    if(req->method==HTTP_HEAD) m=L619_HEAD;
    const uint32_t address=ntohl(address_in_network_order);
    const uint8_t ip[4]={(uint8_t)(address>>24),(uint8_t)(address>>16),(uint8_t)(address>>8),(uint8_t)address};
    char page[L619_PAGE_LIMIT];
    const int status=l619_entry_html(page,ip,exact_https_listener_ready,m,req->uri,false);
    if(status==404) return httpd_resp_send_err(req,HTTPD_404_NOT_FOUND,NULL);
    if(status==405) return httpd_resp_send_err(req,HTTPD_405_METHOD_NOT_ALLOWED,NULL);
    if(status!=200) return httpd_resp_send_err(req,HTTPD_500_INTERNAL_SERVER_ERROR,NULL);
    if(httpd_resp_set_type(req,"text/html; charset=utf-8")!=ESP_OK ||
       httpd_resp_set_hdr(req,"Cache-Control","no-store")!=ESP_OK ||
       httpd_resp_set_hdr(req,"Content-Security-Policy",
               "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'")!=ESP_OK ||
       httpd_resp_set_hdr(req,"Referrer-Policy","no-referrer")!=ESP_OK ||
       httpd_resp_set_hdr(req,"X-Content-Type-Options","nosniff")!=ESP_OK) return ESP_FAIL;
    return httpd_resp_send(req,m==L619_HEAD ? NULL : page,(ssize_t)strlen(page));
}
