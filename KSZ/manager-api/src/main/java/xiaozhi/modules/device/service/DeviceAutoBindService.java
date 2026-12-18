package xiaozhi.modules.device.service;

import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Objects;
import java.util.regex.Pattern;

import org.apache.commons.lang3.StringUtils;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;

import lombok.extern.slf4j.Slf4j;
import xiaozhi.common.exception.RenException;
import xiaozhi.common.redis.RedisKeys;
import xiaozhi.common.redis.RedisUtils;
import xiaozhi.modules.agent.dao.AgentDao;
import xiaozhi.modules.agent.entity.AgentEntity;
import xiaozhi.modules.device.dao.DeviceDao;
import xiaozhi.modules.device.dto.DeviceReportReqDTO;
import xiaozhi.modules.device.entity.DeviceEntity;

@Slf4j
@Service
public class DeviceAutoBindService {
    private static final String SIMULATOR_BOARD = "museum-guide-simulator";
    private static final String LEGACY_SIMULATOR_BOARD = "museum-guide-web-device";
    private static final Pattern LEGACY_VERSIONED_BOARD = Pattern.compile(
            Pattern.quote(SIMULATOR_BOARD)
                    + "-(?:v[0-9]+\\.[0-9]+\\.[0-9]+[a-z0-9]*-[0-9]+-g)?[0-9a-f]{7,12}");

    private final DeviceDao devices;
    private final AgentDao agents;
    private final DeviceAttributeService attributes;
    private final RedisUtils redis;
    private final TransactionTemplate transactions;
    private final String agentId;
    private final String agentName;
    private final boolean simulatorOtaEnabled;

    public DeviceAutoBindService(DeviceDao devices, AgentDao agents, DeviceAttributeService attributes,
            RedisUtils redis, PlatformTransactionManager transactionManager,
            @Value("${KSZ_OTA_AUTO_BIND_AGENT_ID:}") String agentId,
            @Value("${KSZ_OTA_AUTO_BIND_AGENT_NAME:}") String agentName,
            @Value("${KSZ_SIMULATOR_OTA_ENABLED:false}") boolean simulatorOtaEnabled) {
        this.devices = devices;
        this.agents = agents;
        this.attributes = attributes;
        this.redis = redis;
        this.transactions = new TransactionTemplate(transactionManager);
        this.agentId = agentId.trim();
        this.agentName = agentName.trim();
        this.simulatorOtaEnabled = simulatorOtaEnabled;
    }

    public void bindIfAbsent(String deviceId, DeviceReportReqDTO request) {
        boolean autoBindEnabled = !agentId.isEmpty() || !agentName.isEmpty();
        if (!autoBindEnabled && (deviceId == null || firmwareName(request) == null)) {
            return;
        }
        if (deviceId == null) {
            throw new RenException("Invalid device ID");
        }
        String mac = deviceId.toLowerCase(Locale.ROOT);
        if (!deviceId.matches("(?i)([0-9a-f]{2}[:-]){5}[0-9a-f]{2}")) {
            if (autoBindEnabled) {
                throw new RenException("Invalid device ID");
            }
            return;
        }
        DeviceEntity existing = findDevice(mac);
        if (existing != null) {
            if (isSimulatorBoard(existing.getBoard()) && isSimulatorReport(request, mac)) {
                updateSimulatorFirmware(existing, request);
            } else {
                backfillFirmware(existing, request);
            }
            return;
        }
        if (!autoBindEnabled) {
            return;
        }
        if (request == null || request.getApplication() == null
                || StringUtils.isBlank(request.getApplication().getVersion())) {
            throw new RenException("首次自动绑定需要 application.version");
        }
        if (StringUtils.isNotBlank(request.getDeviceId()) && !deviceId.equalsIgnoreCase(request.getDeviceId())) {
            throw new RenException("deviceId 与 Device-Id 请求头不一致");
        }
        AgentEntity agent = resolveTargetAgent();
        Date now = new Date();
        DeviceEntity device = new DeviceEntity();
        device.setId(mac);
        device.setMacAddress(mac);
        device.setAgentId(agent.getId());
        device.setUserId(agent.getUserId());
        device.setCreator(agent.getUserId());
        device.setUpdater(agent.getUserId());
        device.setCreateDate(now);
        device.setUpdateDate(now);
        device.setLastConnectedAt(now);
        device.setAppVersion(request.getApplication().getVersion());
        device.setBoard(request.getBoard() == null ? null : request.getBoard().getType());
        if (device.getBoard() != null && !device.getBoard().isBlank()) {
            device.setFirmwareName(firmwareName(request));
        }
        device.setAutoUpdate(0);
        boolean created;
        try {
            created = Boolean.TRUE.equals(transactions.execute(status -> {
                if (findDevice(mac) != null) {
                    return false;
                }
                devices.insert(device);
                attributes.updateAgentName(mac, agent.getAgentName());
                return true;
            }));
        } catch (DuplicateKeyException e) {
            if (findDevice(mac) == null) {
                throw e;
            }
            return;
        }
        if (created) {
            redis.delete(RedisKeys.getAgentDeviceCountById(agent.getId()));
            log.info("设备首次 OTA 自动绑定: deviceId={}, agentId={}", mac, agent.getId());
        }
    }

    private AgentEntity resolveTargetAgent() {
        QueryWrapper<AgentEntity> target = new QueryWrapper<AgentEntity>().select("id", "user_id", "agent_name");
        if (!agentId.isEmpty()) {
            AgentEntity agent = agents.selectOne(target.eq("id", agentId));
            if (agent == null || agent.getUserId() == null) {
                throw new RenException("首绑智能体 ID 不存在或没有所属账号，请检查自动绑定配置");
            }
            return agent;
        }

        List<AgentEntity> matches = agents.selectList(target.eq("agent_name", agentName).last("LIMIT 2"));
        if (matches.size() != 1 || matches.getFirst().getUserId() == null
                || !agentName.equals(matches.getFirst().getAgentName())) {
            throw new RenException("临时智能体不存在或名称不唯一，请检查自动绑定配置");
        }
        return matches.getFirst();
    }

    private void backfillFirmware(DeviceEntity device, DeviceReportReqDTO request) {
        String name = firmwareName(request);
        if (name == null || device.getFirmwareName() != null
                || StringUtils.isBlank(device.getBoard())
                || !device.getBoard().strip().equals(StringUtils.trimToEmpty(request.getBoard().getType()))
                || StringUtils.isNotBlank(request.getDeviceId())
                        && !device.getMacAddress().equalsIgnoreCase(request.getDeviceId())) {
            return;
        }
        try {
            devices.update(null, new LambdaUpdateWrapper<DeviceEntity>()
                    .set(DeviceEntity::getFirmwareName, name)
                    .eq(DeviceEntity::getId, device.getId())
                    .eq(DeviceEntity::getBoard, device.getBoard())
                    .isNull(DeviceEntity::getFirmwareName));
        } catch (DataAccessException error) {
            log.warn("补录设备固件名失败: deviceId={}", device.getMacAddress());
        }
    }

    private boolean isSimulatorReport(DeviceReportReqDTO request, String mac) {
        if (!simulatorOtaEnabled
                || !"Browser".equals(request.getChipModelName()) || request.getApplication() == null
                || !SIMULATOR_BOARD.equals(request.getApplication().getName())
                || !"web".equals(request.getApplication().getIdfVersion())
                || !mac.equalsIgnoreCase(request.getMacAddress())
                || StringUtils.isNotBlank(request.getDeviceId()) && !mac.equalsIgnoreCase(request.getDeviceId())) {
            return false;
        }
        String board = request.getBoard() == null ? null : request.getBoard().getType();
        String version = request.getApplication().getVersion();
        return SIMULATOR_BOARD.equals(board)
                && version != null && version.length() <= 20 && version.matches("[0-9]+(?:\\.[0-9]+){2,3}");
    }

    private static boolean isSimulatorBoard(String board) {
        return SIMULATOR_BOARD.equals(board) || LEGACY_SIMULATOR_BOARD.equals(board)
                || board != null && LEGACY_VERSIONED_BOARD.matcher(board).matches();
    }

    private void updateSimulatorFirmware(DeviceEntity device, DeviceReportReqDTO request) {
        String name = firmwareName(request);
        if (SIMULATOR_BOARD.equals(device.getBoard())
                && Objects.equals(name, device.getFirmwareName())) {
            return;
        }
        try {
            devices.update(null, new LambdaUpdateWrapper<DeviceEntity>()
                    .set(DeviceEntity::getBoard, SIMULATOR_BOARD)
                    .set(DeviceEntity::getFirmwareName, name)
                    .set(DeviceEntity::getAppVersion, request.getApplication().getVersion())
                    .eq(DeviceEntity::getId, device.getId())
                    .eq(DeviceEntity::getBoard, device.getBoard()));
        } catch (DataAccessException error) {
            log.warn("更新模拟器 OTA 型号失败: deviceId={}", device.getMacAddress());
        }
    }

    private static String firmwareName(DeviceReportReqDTO request) {
        String name = request == null || request.getBoard() == null
                ? null : StringUtils.trimToNull(request.getBoard().getName());
        return name != null && name.length() <= 100 && name.chars().noneMatch(Character::isISOControl)
                ? name : null;
    }

    private DeviceEntity findDevice(String mac) {
        return devices.selectOne(new LambdaQueryWrapper<DeviceEntity>()
                .select(DeviceEntity::getId, DeviceEntity::getMacAddress,
                        DeviceEntity::getBoard, DeviceEntity::getFirmwareName)
                .eq(DeviceEntity::getMacAddress, mac));
    }
}
