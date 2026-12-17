package xiaozhi.modules.device.service;

import java.net.URI;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.List;

import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import xiaozhi.modules.device.vo.UserShowDeviceListVO;

@Component
public class SharedDeviceNames {
    private final RestClient client;
    private final String environment;
    private final String adminUrl;

    public SharedDeviceNames(@Value("${KSZ_MANAGEMENT_API_URL:}") String apiUrl,
            @Value("${KSZ_MANAGEMENT_API_TOKEN:}") String token,
            @Value("${KSZ_DEVICE_ENVIRONMENT:}") String environment,
            @Value("${KSZ_MANAGEMENT_ADMIN_URL:}") String adminUrl) {
        this.environment = environment;
        this.adminUrl = adminUrl.strip().replaceAll("/+$", "");
        if (apiUrl.isBlank()) {
            client = null;
            return;
        }
        if (token.isBlank() || !List.of("museum", "showroom").contains(environment)) {
            throw new IllegalArgumentException("Shared device names require a management token and device environment");
        }
        if (!this.adminUrl.isEmpty()) {
            URI admin = URI.create(this.adminUrl);
            if (!List.of("https", "http").contains(admin.getScheme()) || admin.getHost() == null
                    || admin.getUserInfo() != null || admin.getQuery() != null || admin.getFragment() != null) {
                throw new IllegalArgumentException("Invalid KSZ_MANAGEMENT_ADMIN_URL");
            }
        }
        SimpleClientHttpRequestFactory transport = new SimpleClientHttpRequestFactory();
        transport.setConnectTimeout(Duration.ofSeconds(2));
        transport.setReadTimeout(Duration.ofSeconds(3));
        client = RestClient.builder().baseUrl(apiUrl.strip().replaceAll("/+$", ""))
                .defaultHeaders(headers -> headers.setBearerAuth(token))
                .requestFactory(transport).build();
    }

    public void populate(List<UserShowDeviceListVO> devices) {
        if (client == null) {
            return;
        }
        List<UserShowDeviceListVO> eligible = devices.stream()
                .filter(device -> normalizeMac(device.getMacAddress()) != null).toList();
        Map<String, JsonNode> namesByMac = new LinkedHashMap<>();
        for (int start = 0; start < eligible.size(); start += 100) {
            var batch = eligible.subList(start, Math.min(start + 100, eligible.size()));
            var response = client.post().uri("/devices/names").contentType(MediaType.APPLICATION_JSON)
                    .body(Map.of("environment", environment, "devices", batch.stream()
                            .map(device -> namePayload(normalizeMac(device.getMacAddress()), device.getAlias()))
                            .toList()))
                    .retrieve().body(JsonNode.class);
            if (response == null || !response.path("names").isObject()) {
                throw new RestClientException("Invalid device name response");
            }
            response.path("names").fields().forEachRemaining(entry -> namesByMac.put(entry.getKey(), entry.getValue()));
        }
        for (var device : eligible) {
            String mac = normalizeMac(device.getMacAddress());
            JsonNode name = namesByMac.get(mac);
            if (name == null) {
                continue;
            }
            device.setAlias(name.isNull() ? null : name.asText());
            device.setSharedName(true);
            if (!adminUrl.isEmpty()) {
                device.setManageUrl(adminUrl + "/#/devices?mac=" + URLEncoder.encode(mac, StandardCharsets.UTF_8));
            }
        }
    }

    public boolean rename(String address, String alias) {
        String mac = normalizeMac(address);
        if (client == null || mac == null) {
            return false;
        }
        Map<String, Object> payload = namePayload(mac, alias);
        payload.put("environment", environment);
        var response = client.put().uri("/devices/name").contentType(MediaType.APPLICATION_JSON)
                .body(payload).retrieve().body(JsonNode.class);
        if (response == null || !response.path("linked").isBoolean()) {
            throw new RestClientException("Invalid device rename response");
        }
        return response.path("linked").asBoolean();
    }

    private static Map<String, Object> namePayload(String mac, String name) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("device_mac", mac);
        payload.put("name", name);
        return payload;
    }

    private static String normalizeMac(String value) {
        if (value == null) {
            return null;
        }
        String compact = value.strip().replace(":", "").replace("-", "");
        return compact.matches("[0-9A-Fa-f]{12}")
                ? compact.toUpperCase(Locale.ROOT).replaceAll("(.{2})(?!$)", "$1:")
                : null;
    }
}
