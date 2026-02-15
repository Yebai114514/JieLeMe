import hashlib
import json
import time
import statistics
import platform
import random
from typing import Dict, List, Optional, Tuple, Any

class AuthService:
    """认证服务类，处理人机验证逻辑"""
    
    def __init__(self):
        # 用于存储会话验证数据的内存存储
        # 在生产环境中，建议使用Redis等分布式存储
        self.session_store = {}
        # 存储已知的bot特征
        self.bot_signatures = {
            "headless_chrome": ["HeadlessChrome", "chromedriver", "headless"],
            "selenium": ["selenium", "webdriver", "webdriveragent"],
            "phantomjs": ["phantomjs"],
            "puppeteer": ["puppeteer", "chrome-extension"],
            "bots": ["bot", "crawler", "spider", "scraper", "bot", "crawl", "spider"],
            "automation": ["automation", "test", "jest", "mocha", "cypress"],
            "proxy": ["proxy", "vpn", "tor", "anonymous"],
            "emulator": ["emulator", "simulator", "virtual", "vmware", "virtualbox"]
        }
        # 设备特征权重
        self.device_feature_weights = {
            "canvas_hash": 0.1,
            "webgl_hash": 0.08,
            "audio_hash": 0.06,
            "timezone": 0.05,
            "screen_info": 0.07,
            "platform_info": 0.06,
            "browser_features": 0.09
        }
        # 设备指纹历史（用于检测指纹变化）
        self.device_fingerprints = {}
    
    def generate_session_id(self, user_agent: str, ip: str) -> str:
        """生成会话ID"""
        data = f"{user_agent}:{ip}:{time.time()}:{random.random()}"
        return hashlib.sha256(data.encode()).hexdigest()
    
    def collect_browser_info(self, request) -> Dict[str, str]:
        """收集浏览器信息"""
        headers = request.headers
        return {
            "user_agent": headers.get("user-agent", ""),
            "accept_language": headers.get("accept-language", ""),
            "accept_encoding": headers.get("accept-encoding", ""),
            "connection": headers.get("connection", ""),
            "upgrade_insecure_requests": headers.get("upgrade-insecure-requests", ""),
            "accept": headers.get("accept", ""),
            "sec_ch_ua": headers.get("sec-ch-ua", ""),
            "sec_ch_ua_mobile": headers.get("sec-ch-ua-mobile", ""),
            "sec_ch_ua_platform": headers.get("sec-ch-ua-platform", ""),
            "sec_ch_ua_model": headers.get("sec-ch-ua-model", ""),
            "sec_ch_ua_full_version": headers.get("sec-ch-ua-full-version", ""),
            "sec_ch_ua_platform_version": headers.get("sec-ch-ua-platform-version", ""),
            "sec_ch_ua_arch": headers.get("sec-ch-ua-arch", ""),
            "sec_ch_ua_bitness": headers.get("sec-ch-ua-bitness", ""),
            "sec_ch_ua_full_version_list": headers.get("sec-ch-ua-full-version-list", ""),
            "sec_fetch_site": headers.get("sec-fetch-site", ""),
            "sec_fetch_mode": headers.get("sec-fetch-mode", ""),
            "sec_fetch-user": headers.get("sec-fetch-user", ""),
            "sec_fetch-dest": headers.get("sec-fetch-dest", ""),
            "sec-fetch-force-cache": headers.get("sec-fetch-force-cache", ""),
            "sec-fetch-priority": headers.get("sec-fetch-priority", ""),
            "origin": headers.get("origin", ""),
            "referer": headers.get("referer", ""),
            "dnt": headers.get("dnt", ""),
            "x-forwarded-for": headers.get("x-forwarded-for", ""),
            "x-real-ip": headers.get("x-real-ip", ""),
            "via": headers.get("via", ""),
            "forwarded": headers.get("forwarded", ""),
            "x-requested-with": headers.get("x-requested-with", ""),
            "content-type": headers.get("content-type", ""),
            "content-length": headers.get("content-length", ""),
            "accept-charset": headers.get("accept-charset", ""),
            "keep-alive": headers.get("keep-alive", ""),
            "proxy-connection": headers.get("proxy-connection", ""),
            "pragma": headers.get("pragma", ""),
            "cache-control": headers.get("cache-control", ""),
            "if-modified-since": headers.get("if-modified-since", ""),
            "if-none-match": headers.get("if-none-match", ""),
        }
    
    def calculate_mouse_metrics(self, mouse_trajectory: List[Dict[str, float]]) -> Dict[str, float]:
        """计算鼠标轨迹指标，支持触摸事件"""
        if not mouse_trajectory:
            return {}
        
        # 过滤出有效的轨迹点（排除重复或无效的点）
        valid_points = []
        for point in mouse_trajectory:
            if "x" in point and "y" in point and "time" in point:
                valid_points.append(point)
        
        if len(valid_points) < 2:
            return {
                "total_points": len(valid_points),
                "is_mobile": any("type" in p and p["type"].startswith("touch") for p in valid_points)
            }
        
        # 计算移动距离
        distances = []
        for i in range(1, len(valid_points)):
            prev = valid_points[i-1]
            curr = valid_points[i]
            distance = ((curr["x"] - prev["x"]) ** 2 + (curr["y"] - prev["y"]) ** 2) ** 0.5
            distances.append(distance)
        
        # 计算速度
        speeds = []
        for i in range(1, len(valid_points)):
            prev = valid_points[i-1]
            curr = valid_points[i]
            distance = ((curr["x"] - prev["x"]) ** 2 + (curr["y"] - prev["y"]) ** 2) ** 0.5
            time_diff = curr["time"] - prev["time"]
            if time_diff > 0:
                speed = distance / time_diff
                speeds.append(speed)
        
        # 计算加速度
        accelerations = []
        for i in range(1, len(speeds)):
            accel = abs(speeds[i] - speeds[i-1])
            accelerations.append(accel)
        
        # 计算停留时间
        pauses = []
        for i in range(1, len(valid_points)):
            prev = valid_points[i-1]
            curr = valid_points[i]
            time_diff = curr["time"] - prev["time"]
            if time_diff > 0.1 and ((curr["x"] - prev["x"]) ** 2 + (curr["y"] - prev["y"]) ** 2) ** 0.5 < 5:
                pauses.append(time_diff)
        
        # 检测是否为移动设备
        is_mobile = any("type" in p and p["type"].startswith("touch") for p in valid_points)
        
        # 计算轨迹的平滑度（基于速度变化）
        smoothness = 0
        if len(speeds) > 1:
            speed_changes = []
            for i in range(1, len(speeds)):
                speed_changes.append(abs(speeds[i] - speeds[i-1]))
            if speed_changes:
                smoothness = 1 / (1 + statistics.mean(speed_changes)) if statistics.mean(speed_changes) > 0 else 1
        
        # 计算轨迹的随机性（基于方向变化）
        direction_changes = 0
        if len(valid_points) > 3:
            for i in range(2, len(valid_points)):
                prev_dir_x = valid_points[i-1]["x"] - valid_points[i-2]["x"]
                prev_dir_y = valid_points[i-1]["y"] - valid_points[i-2]["y"]
                curr_dir_x = valid_points[i]["x"] - valid_points[i-1]["x"]
                curr_dir_y = valid_points[i]["y"] - valid_points[i-1]["y"]
                
                prev_dir = (prev_dir_x, prev_dir_y)
                curr_dir = (curr_dir_x, curr_dir_y)
                
                if prev_dir != (0, 0) and curr_dir != (0, 0):
                    # 计算方向向量的点积
                    dot_product = prev_dir[0] * curr_dir[0] + prev_dir[1] * curr_dir[1]
                    prev_magnitude = (prev_dir[0] ** 2 + prev_dir[1] ** 2) ** 0.5
                    curr_magnitude = (curr_dir[0] ** 2 + curr_dir[1] ** 2) ** 0.5
                    
                    if prev_magnitude > 0 and curr_magnitude > 0:
                        cos_theta = dot_product / (prev_magnitude * curr_magnitude)
                        # 如果方向变化大于90度，计数
                        if cos_theta < 0:
                            direction_changes += 1
        
        return {
            "total_points": len(valid_points),
            "total_distance": sum(distances) if distances else 0,
            "avg_speed": statistics.mean(speeds) if speeds else 0,
            "max_speed": max(speeds) if speeds else 0,
            "min_speed": min(speeds) if speeds else 0,
            "speed_std": statistics.stdev(speeds) if len(speeds) > 1 else 0,
            "avg_acceleration": statistics.mean(accelerations) if accelerations else 0,
            "total_pauses": len(pauses),
            "avg_pause_duration": statistics.mean(pauses) if pauses else 0,
            "is_mobile": is_mobile,
            "smoothness": smoothness,
            "direction_changes": direction_changes,
            "trajectory_duration": valid_points[-1]["time"] - valid_points[0]["time"] if valid_points else 0
        }
    
    def calculate_browser_fingerprint(self, browser_info: Dict[str, str], client_data: Dict = None) -> str:
        """计算浏览器指纹"""
        data = {
            **browser_info,
            "client_data": client_data or {}
        }
        data_str = json.dumps(data, sort_keys=True)
        return hashlib.md5(data_str.encode()).hexdigest()
    
    def analyze_device_fingerprint(self, fingerprint: str, client_ip: str) -> Dict[str, float]:
        """分析设备指纹"""
        analysis = {
            "fingerprint_consistency": 1.0,
            "is_new_device": 0.0
        }
        
        # 检查指纹历史
        if client_ip in self.device_fingerprints:
            previous_fingerprints = self.device_fingerprints[client_ip]
            if fingerprint in previous_fingerprints:
                # 指纹一致
                analysis["fingerprint_consistency"] = 1.0
            else:
                # 指纹变化
                analysis["fingerprint_consistency"] = 0.5
                analysis["is_new_device"] = 1.0
            
            # 更新指纹历史
            previous_fingerprints.add(fingerprint)
            if len(previous_fingerprints) > 10:
                # 保留最近10个指纹
                previous_fingerprints = set(list(previous_fingerprints)[-10:])
                self.device_fingerprints[client_ip] = previous_fingerprints
        else:
            # 新设备
            self.device_fingerprints[client_ip] = {fingerprint}
            analysis["is_new_device"] = 1.0
        
        return analysis
    
    def detect_browser_features(self, browser_info: Dict[str, str]) -> Dict[str, bool]:
        """检测浏览器特征"""
        user_agent = browser_info.get("user_agent", "").lower()
        
        features = {
            "has_modern_headers": bool(browser_info.get("sec_ch_ua")),
            "has_security_headers": bool(browser_info.get("sec_fetch_site")),
            "has_mobile_indicator": browser_info.get("sec_ch_ua_mobile") == "?1",
            "has_desktop_indicator": browser_info.get("sec_ch_ua_mobile") == "?0",
            "has_platform_info": bool(browser_info.get("sec_ch_ua_platform")),
            "has_dnt": bool(browser_info.get("dnt")),
            "is_modern_browser": any(browser in user_agent for browser in ["chrome", "firefox", "safari", "edge"]),
            "is_old_browser": any(old_browser in user_agent for old_browser in ["ie", "internet explorer", "msie"]),
            "is_mobile_browser": any(mobile in user_agent for mobile in ["mobile", "android", "iphone", "ipad", "ios"]),
            "is_tablet": any(tablet in user_agent for tablet in ["tablet", "ipad"]),
            "is_bot_like": any(bot in user_agent for bot in ["bot", "crawler", "spider"])
        }
        
        return features
    
    def analyze_network_environment(self, request) -> Dict[str, any]:
        """分析网络环境"""
        headers = request.headers
        client_ip = request.client.host if request.client else "unknown"
        
        # 检查代理
        is_proxied = any(headers.get(header) for header in ["x-forwarded-for", "via", "forwarded"])
        
        # 检查VPN/匿名网络
        suspicious_headers = [
            "x-forwarded-for", "via", "forwarded", "proxy-connection"
        ]
        proxy_score = sum(1 for header in suspicious_headers if headers.get(header)) / len(suspicious_headers)
        
        return {
            "client_ip": client_ip,
            "is_proxied": is_proxied,
            "proxy_score": proxy_score,
            "has_consistent_ip": True  # 简化处理，实际应检查IP一致性
        }
    
    def analyze_time_patterns(self, request) -> Dict[str, any]:
        """分析时间模式"""
        current_time = time.time()
        local_time = time.localtime(current_time)
        
        return {
            "timestamp": current_time,
            "hour_of_day": local_time.tm_hour,
            "day_of_week": local_time.tm_wday,
            "is_working_hours": 9 <= local_time.tm_hour <= 18,
            "is_weekend": local_time.tm_wday >= 5
        }
    
    def detect_emulation(self, browser_info: Dict[str, str], client_data: Dict = None) -> float:
        """检测模拟器/虚拟机"""
        user_agent = browser_info.get("user_agent", "").lower()
        
        # 模拟器特征
        emulation_signatures = [
            "emulator", "simulator", "virtual", "vmware", "virtualbox",
            "genymotion", "android sdk", "avd", "qemu", "bochs"
        ]
        
        detected_signatures = 0
        for signature in emulation_signatures:
            if signature in user_agent:
                detected_signatures += 1
        
        # 客户端数据中的模拟器特征
        if client_data:
            if client_data.get("is_emulator"):
                detected_signatures += 2
            if client_data.get("screen_width") and client_data.get("screen_width") > 4096:
                detected_signatures += 1
        
        # 计算模拟器可能性分数
        emulation_score = min(detected_signatures / 5, 1.0)
        return emulation_score
    
    def detect_bot_signatures(self, browser_info: Dict[str, str]) -> List[str]:
        """检测浏览器中的bot特征"""
        detected_signatures = []
        user_agent = browser_info.get("user_agent", "").lower()
        
        for bot_type, signatures in self.bot_signatures.items():
            for signature in signatures:
                if signature.lower() in user_agent:
                    detected_signatures.append(f"{bot_type}:{signature}")
        
        return detected_signatures
    
    def analyze_user_behavior(self, browser_info: Dict[str, str], mouse_metrics: Dict[str, float], mouse_trajectory: List[Dict[str, float]], request=None, client_data: Dict = None) -> float:
        """分析用户行为，返回人类可能性分数"""
        score = 0.0
        
        # 1. 浏览器信息分析 (20%)
        user_agent = browser_info.get("user_agent", "")
        if user_agent:
            score += 0.05
            
            # 检查是否有bot特征
            bot_signatures = self.detect_bot_signatures(browser_info)
            if not bot_signatures:
                score += 0.1
            else:
                score -= 0.2
        
        if browser_info.get("accept_language"):
            score += 0.02
        
        if browser_info.get("sec_ch_ua"):
            score += 0.03
        
        if browser_info.get("sec_ch_ua_mobile"):
            score += 0.02
        
        if browser_info.get("sec_ch_ua_platform"):
            score += 0.02
        
        if browser_info.get("accept"):
            score += 0.01
        
        # 2. 浏览器特征分析 (10%)
        browser_features = self.detect_browser_features(browser_info)
        if browser_features.get("has_modern_headers"):
            score += 0.03
        if browser_features.get("has_security_headers"):
            score += 0.02
        if browser_features.get("is_modern_browser"):
            score += 0.03
        if browser_features.get("is_old_browser"):
            score -= 0.05
        if browser_features.get("is_bot_like"):
            score -= 0.1
        
        # 3. 鼠标轨迹分析 (30%)
        total_points = mouse_metrics.get("total_points", 0)
        if total_points > 20:
            score += 0.1
        elif total_points > 10:
            score += 0.05
        elif total_points < 5:
            score -= 0.1
        
        # 检查速度分布（人类操作通常有更多变化）
        speed_std = mouse_metrics.get("speed_std", 0)
        if speed_std > 15:
            score += 0.1
        elif speed_std > 5:
            score += 0.05
        elif speed_std < 2:
            score -= 0.05
        
        # 检查是否有停留（人类操作通常会有停留）
        total_pauses = mouse_metrics.get("total_pauses", 0)
        if total_pauses > 2:
            score += 0.08
        elif total_pauses > 0:
            score += 0.04
        
        # 检查平均速度是否合理
        avg_speed = mouse_metrics.get("avg_speed", 0)
        is_mobile = mouse_metrics.get("is_mobile", False)
        
        if is_mobile:
            # 移动设备的速度范围
            if 50 <= avg_speed <= 300:
                score += 0.1
            elif avg_speed < 20 or avg_speed > 500:
                score -= 0.1
        else:
            # 桌面设备的速度范围
            if 100 <= avg_speed <= 500:
                score += 0.1
            elif avg_speed < 50 or avg_speed > 800:
                score -= 0.1
        
        # 检查加速度是否合理
        avg_acceleration = mouse_metrics.get("avg_acceleration", 0)
        if 10 < avg_acceleration < 800:
            score += 0.08
        elif avg_acceleration > 2000:
            score -= 0.05
        
        # 检查总移动距离是否合理
        total_distance = mouse_metrics.get("total_distance", 0)
        if total_distance > 200:
            score += 0.08
        elif total_distance < 50:
            score -= 0.05
        
        # 检查轨迹平滑度
        smoothness = mouse_metrics.get("smoothness", 0)
        if 0.1 < smoothness < 0.9:
            score += 0.05
        
        # 检查方向变化
        direction_changes = mouse_metrics.get("direction_changes", 0)
        if direction_changes > 3:
            score += 0.05
        elif direction_changes == 0 and total_points > 10:
            score -= 0.05
        
        # 检查轨迹持续时间
        trajectory_duration = mouse_metrics.get("trajectory_duration", 0)
        if 1 < trajectory_duration < 30:
            score += 0.05
        elif trajectory_duration < 0.5:
            score -= 0.1
        
        # 4. 设备类型特定分析 (10%)
        if is_mobile:
            # 移动设备特定检查
            if browser_info.get("sec_ch_ua_mobile") == "?1":
                score += 0.05
            if browser_features.get("is_mobile_browser"):
                score += 0.03
        else:
            # 桌面设备特定检查
            if browser_info.get("sec_ch_ua_mobile") == "?0":
                score += 0.05
            if not browser_features.get("is_mobile_browser"):
                score += 0.03
        
        # 5. 网络环境分析 (10%)
        if request:
            network_analysis = self.analyze_network_environment(request)
            if not network_analysis.get("is_proxied"):
                score += 0.05
            if network_analysis.get("proxy_score") < 0.5:
                score += 0.03
        
        # 6. 行为模式分析 (5%)
        # 检查是否有点击事件
        has_clicks = any("click" in p and p["click"] for p in mouse_trajectory)
        if has_clicks:
            score += 0.05
        
        # 7. 时间分析 (5%)
        # 检查验证过程的总时间
        current_time = time.time()
        if hasattr(self, "start_time"):
            total_time = current_time - self.start_time
            if 2 < total_time < 60:
                score += 0.05
            elif total_time < 1:
                score -= 0.1
        
        # 8. 模拟器检测 (5%)
        emulation_score = self.detect_emulation(browser_info, client_data)
        if emulation_score < 0.3:
            score += 0.05
        elif emulation_score > 0.7:
            score -= 0.1
        
        # 确保分数在合理范围内
        score = max(0, min(score, 1.0))
        
        return score
    
    def verify_human(self, request, mouse_trajectory: List[Dict[str, float]], client_data: Dict = None) -> Tuple[bool, float, Dict[str, Any]]:
        """验证是否为人类"""
        # 记录开始时间
        self.start_time = time.time()
        
        # 收集浏览器信息
        browser_info = self.collect_browser_info(request)
        
        # 计算鼠标轨迹指标
        mouse_metrics = self.calculate_mouse_metrics(mouse_trajectory)
        
        # 生成浏览器指纹
        fingerprint = self.calculate_browser_fingerprint(browser_info, client_data)
        
        # 检测bot特征
        bot_signatures = self.detect_bot_signatures(browser_info)
        
        # 分析设备指纹
        client_ip = request.client.host if request.client else "unknown"
        fingerprint_analysis = self.analyze_device_fingerprint(fingerprint, client_ip)
        
        # 分析浏览器特征
        browser_features = self.detect_browser_features(browser_info)
        
        # 分析网络环境
        network_analysis = self.analyze_network_environment(request)
        
        # 分析时间模式
        time_analysis = self.analyze_time_patterns(request)
        
        # 分析用户行为
        human_score = self.analyze_user_behavior(
            browser_info, 
            mouse_metrics, 
            mouse_trajectory, 
            request=request, 
            client_data=client_data
        )
        
        # 设定阈值
        threshold = 0.6
        is_human = human_score >= threshold
        
        # 记录验证结果
        session_id = self.generate_session_id(
            browser_info.get("user_agent", ""),
            client_ip
        )
        
        # 构建详细信息
        verification_info = {
            "session_id": session_id,
            "timestamp": time.time(),
            "ip": client_ip,
            "browser_info": browser_info,
            "mouse_metrics": mouse_metrics,
            "mouse_trajectory_sample": mouse_trajectory[:10] if len(mouse_trajectory) > 10 else mouse_trajectory,
            "total_trajectory_points": len(mouse_trajectory),
            "browser_fingerprint": fingerprint,
            "fingerprint_analysis": fingerprint_analysis,
            "browser_features": browser_features,
            "network_analysis": network_analysis,
            "time_analysis": time_analysis,
            "detected_bot_signatures": bot_signatures,
            "human_score": human_score,
            "threshold": threshold,
            "is_human": is_human,
            "verification_duration": time.time() - self.start_time,
            "device_type": "mobile" if mouse_metrics.get("is_mobile", False) else "desktop",
            "client_data": client_data or {}
        }
        
        self.session_store[session_id] = verification_info
        
        # 打印详细信息
        print("\n" + "="*100)
        print("VERIFICATION DETAILS")
        print("="*100)
        print(f"Session ID: {session_id}")
        print(f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(verification_info['timestamp']))}")
        print(f"IP Address: {verification_info['ip']}")
        print(f"Device Type: {verification_info['device_type']}")
        print(f"Browser Fingerprint: {fingerprint}")
        print(f"Fingerprint Consistency: {fingerprint_analysis['fingerprint_consistency']:.3f}")
        print(f"Is New Device: {'Yes' if fingerprint_analysis['is_new_device'] else 'No'}")
        print(f"Detected Bot Signatures: {bot_signatures or 'None'}")
        print(f"Verification Duration: {verification_info['verification_duration']:.3f}s")
        print(f"Network Analysis: Proxied={network_analysis['is_proxied']}, Proxy Score={network_analysis['proxy_score']:.3f}")
        print(f"Time Analysis: {time_analysis['hour_of_day']}:00, {'Weekend' if time_analysis['is_weekend'] else 'Weekday'}")
        
        print("\nBrowser Features:")
        for key, value in browser_features.items():
            if value:
                print(f"  {key}: {value}")
        
        print("\nBrowser Information:")
        for key, value in browser_info.items():
            if value and key not in ['user_agent']:
                print(f"  {key}: {value}")
        print(f"  user_agent: {browser_info.get('user_agent', '')[:100]}...")
        
        print("\nMouse Metrics:")
        for key, value in mouse_metrics.items():
            if isinstance(value, float):
                print(f"  {key}: {value:.3f}")
            else:
                print(f"  {key}: {value}")
        
        print(f"\nTotal Trajectory Points: {verification_info['total_trajectory_points']}")
        print(f"Human Score: {human_score:.3f}")
        print(f"Threshold: {threshold}")
        print(f"Verification Result: {'HUMAN' if is_human else 'BOT'}")
        
        if client_data:
            print("\nClient Data:")
            for key, value in client_data.items():
                print(f"  {key}: {value}")
        
        print("="*100 + "\n")
        
        return is_human, human_score, verification_info
    
    def get_verification_challenge(self, session_id: str) -> Dict:
        """获取验证挑战（如果需要）"""
        # 这里可以实现更复杂的验证挑战，如图片验证码、数学题等
        # 目前返回一个简单的挑战
        challenges = [
            {
                "type": "mouse_movement",
                "instructions": "请移动鼠标以完成验证",
                "session_id": session_id,
            },
            {
                "type": "click_pattern",
                "instructions": "请按照顺序点击指定位置",
                "session_id": session_id,
                "targets": [
                    {"x": random.randint(100, 700), "y": random.randint(100, 500)},
                    {"x": random.randint(100, 700), "y": random.randint(100, 500)},
                    {"x": random.randint(100, 700), "y": random.randint(100, 500)}
                ]
            }
        ]
        
        return random.choice(challenges)

# 创建全局认证服务实例
auth_service = AuthService()