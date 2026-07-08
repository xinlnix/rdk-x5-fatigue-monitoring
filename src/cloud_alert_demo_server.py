#!/usr/bin/env python3
"""Local cloud-alert dashboard for the fatigue-driving demo.

This is intentionally dependency-free. It receives the same JSON payloads that
the detector can POST to a phone/cloud endpoint and shows them in a browser.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


ALERT_STAGES = {"二级预警", "三级强预警"}
REST_STATE = {
    "enabled": False,
    "started_at": None,
    "started_at_epoch": None,
    "updated_at": None,
    "mode": "quiet",
    "mode_updated_at": None,
    "last_interruption": None,
}
LAST_DRIVER_EVENT = {}

REST_MODES = {
    "quiet": {
        "name": "安静闭眼",
        "tag": "优先恢复",
        "detail": "停车后闭眼放松或短时小睡，适合中重度疲劳。",
    },
    "music": {
        "name": "舒缓音乐",
        "tag": "轻度唤醒",
        "detail": "低音量、稳定节奏，适合轻度困倦或情绪紧张。",
    },
    "opera": {
        "name": "戏曲/广播",
        "tag": "熟悉声音",
        "detail": "用熟悉内容维持清醒感，适合短暂停车调整。",
    },
    "breathing": {
        "name": "呼吸放松",
        "tag": "降低紧张",
        "detail": "按节奏深呼吸，适合疲劳伴随焦躁或注意力下降。",
    },
    "walk": {
        "name": "下车活动",
        "tag": "体动恢复",
        "detail": "活动颈肩、补水、远眺，适合久坐和轻中度疲劳。",
    },
}
DEFAULT_FIELDS = (
    "time",
    "event_kind",
    "driver_switch",
    "driver",
    "driver_id",
    "driver_switch_notice_active",
    "driver_switch_notice",
    "driver_switch_notice_payload",
    "driver_embedding_distance",
    "driver_embedding_margin",
    "driver_appearance_distance",
    "driver_combined_distance",
    "current_driver_landmark_distance",
    "current_driver_appearance_distance",
    "current_driver_combined_distance",
    "current_driver_strict_match",
    "current_driver_weak_match",
    "driver_switch_candidate",
    "driver_switch_candidate_reason",
    "driver_switch_confirm_frames",
    "driver_switch_confirm_target_frames",
    "old_driver",
    "old_driver_id",
    "old_driver_session_id",
    "old_drive_start_time",
    "old_drive_end_time",
    "old_drive_duration_seconds",
    "old_drive_duration_text",
    "new_driver",
    "new_driver_id",
    "new_driver_session_id",
    "new_drive_start_time",
    "new_previous_drive_end_time",
    "driver_switch_reason",
    "fatigue_level",
    "fatigue_score",
    "raw_fatigue_score",
    "smoothed_fatigue_score",
    "eye_closing_velocity",
    "eye_reopening_velocity",
    "slow_eye_event_score",
    "slow_eye_event_reason",
    "yawn_lifecycle_valid",
    "yawn_lifecycle_score",
    "yawn_lifecycle_reason",
    "yawn_peak_ratio",
    "evidence_short_score",
    "evidence_mid_score",
    "evidence_long_score",
    "evidence_combined_score",
    "evidence_level",
    "evidence_reason",
    "alert_stage",
    "attention_level",
    "attention_risk_score",
    "attention_reason",
    "dual_risk_state",
    "dual_risk_reason",
    "current_drive_duration_text",
    "occlusion_state",
    "occlusion_detail",
    "eye_diagnostic_text",
    "perclos20",
    "perclos60",
    "perclos_adaptive",
    "continuous_eye_close_seconds",
    "blink_rate",
    "yawn_rate",
    "microsleep_rate",
    "nod_rate",
    "drowsy_nod_rate",
    "gaze_state",
    "gaze_away_duration",
    "pose_state",
    "head_down_context",
    "head_down_context_reason",
    "head_down_class",
    "head_down_reason",
    "head_down_separation_rule",
    "handling_suggestion",
    "pre_drive_state_available",
    "pre_drive_risk_score",
    "pre_drive_risk_level",
    "pre_drive_summary",
    "pre_drive_suggestion",
    "external_behavior_available",
    "external_behavior_fresh",
    "external_behavior_source",
    "external_behavior_age_seconds",
    "external_behavior_summary",
    "external_phone_detected",
    "external_driver_absent",
    "external_body_slump",
    "external_mask_detected",
    "external_sunglasses_detected",
    "external_seatbelt_detected",
    "evidence_package_path",
    "left_ear",
    "right_ear",
    "mouth_open_ratio",
    "mouth_threshold",
    "eye_confidence",
    "mouth_confidence",
    "monitor_confidence",
    "fusion_mode",
    "left_eye_state",
    "right_eye_state",
    "mouth_valid",
    "mouth_occlusion_score",
    "left_eye_occlusion_score",
    "right_eye_occlusion_score",
    "rest_mode_active",
    "rest_mode_source",
    "rest_duration_seconds",
    "rest_duration_text",
    "driving_state",
    "effective_rest_state",
    "rest_note",
    "rest_state_machine",
    "rest_state_text",
    "rest_behavior",
    "rest_quality",
    "rest_progress_text",
    "rest_recommend_level",
    "rest_recommend_minutes",
    "rest_recommend_seconds",
    "rest_recommendation",
    "rest_recommend_reason",
    "pre_rest_snapshot_time",
    "pre_rest_fatigue_level",
    "pre_rest_visual_score",
    "pre_rest_attention_score",
    "pre_rest_perclos20",
    "pre_rest_perclos60",
    "pre_rest_eye_close_seconds",
    "pre_rest_yawn_rate",
    "pre_rest_drowsy_nod_rate",
    "pre_rest_risk_integrator",
    "fatigue_candidate_level",
    "instant_fatigue_level",
    "severity_explain",
    "visual_fatigue_score",
    "risk_integrator",
)


def now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def get_rest_state() -> dict:
    enabled = bool(REST_STATE.get("enabled"))
    started_epoch = REST_STATE.get("started_at_epoch")
    duration = max(0.0, time.time() - float(started_epoch)) if enabled and started_epoch else 0.0
    mode = REST_STATE.get("mode") or "quiet"
    mode_info = REST_MODES.get(mode, REST_MODES["quiet"])
    return {
        "enabled": enabled,
        "started_at": REST_STATE.get("started_at"),
        "updated_at": REST_STATE.get("updated_at"),
        "duration_seconds": round(duration, 2),
        "duration_text": format_duration(duration),
        "source": "dashboard_button",
        "mode": mode,
        "mode_name": mode_info["name"],
        "mode_tag": mode_info["tag"],
        "mode_detail": mode_info["detail"],
        "mode_updated_at": REST_STATE.get("mode_updated_at"),
        "note": "本机网页按钮模拟停车休息；实物版可替换为GPS静止、车速或实体按键。",
    }


def set_rest_enabled(enabled: bool) -> dict:
    REST_STATE["enabled"] = bool(enabled)
    REST_STATE["updated_at"] = now_text()
    if enabled:
        REST_STATE["started_at"] = now_text()
        REST_STATE["started_at_epoch"] = time.time()
    else:
        REST_STATE["started_at"] = None
        REST_STATE["started_at_epoch"] = None
    return get_rest_state()


def set_rest_mode(mode: str) -> dict:
    if mode not in REST_MODES:
        mode = "quiet"
    REST_STATE["mode"] = mode
    REST_STATE["mode_updated_at"] = now_text()
    REST_STATE["updated_at"] = now_text()
    return get_rest_state()


def rest_target_seconds_from_event(event: dict | None) -> int:
    if not event:
        return 5 * 60
    seconds = as_float(event.get("rest_recommend_seconds"), 0.0)
    if seconds > 0:
        return int(seconds)
    level = str(event.get("pre_rest_fatigue_level") or event.get("rest_recommend_level") or event.get("fatigue_level") or "")
    visual = max(as_float(event.get("pre_rest_visual_score"), 0.0), as_float(event.get("visual_fatigue_score"), 0.0))
    integrator = max(as_float(event.get("pre_rest_risk_integrator"), 0.0), as_float(event.get("risk_integrator"), 0.0))
    if "重度" in level or "SEVERE" in level or visual >= 0.78 or integrator >= 0.78:
        return 20 * 60
    if "中度" in level or "MODERATE" in level or visual >= 0.52 or integrator >= 0.55:
        return 15 * 60
    if "轻度" in level or "MILD" in level or visual >= 0.25 or integrator >= 0.25:
        return 8 * 60
    return 5 * 60


def build_rest_interruption_event(rest_before_stop: dict, latest_event: dict | None) -> dict | None:
    elapsed = as_float(rest_before_stop.get("duration_seconds"), 0.0)
    target = rest_target_seconds_from_event(latest_event)
    if elapsed >= target:
        return None
    latest_event = latest_event or {}
    driver = latest_event.get("driver") or LAST_DRIVER_EVENT.get("driver") or "未识别"
    driver_id = latest_event.get("driver_id") or LAST_DRIVER_EVENT.get("driver_id")
    remaining = max(0, int(target - elapsed))
    event = {
        "id": None,
        "received_at": now_text(),
        "type": "rest_intervention",
        "source_path": "/api/rest/toggle",
        "driver": driver,
        "driver_id": driver_id,
        "fatigue_level": latest_event.get("pre_rest_fatigue_level") or latest_event.get("fatigue_level") or "休息不足",
        "fatigue_score": as_float(latest_event.get("visual_fatigue_score"), as_float(latest_event.get("fatigue_score"), 0.0)),
        "alert_stage": "休息不足干预",
        "attention_level": latest_event.get("attention_level") or "-",
        "attention_risk_score": as_float(latest_event.get("attention_risk_score"), 0.0),
        "current_drive_start_time": latest_event.get("current_drive_start_time") or "-",
        "current_drive_duration_text": latest_event.get("current_drive_duration_text") or "-",
        "rest_mode_active": False,
        "rest_state_machine": "INVALID_REST",
        "rest_state_text": "休息不足",
        "rest_behavior": "用户手动结束停车休息模拟",
        "rest_quality": "较差",
        "rest_duration_seconds": round(elapsed, 2),
        "rest_duration_text": rest_before_stop.get("duration_text") or format_duration(elapsed),
        "rest_recommend_seconds": target,
        "rest_recommend_minutes": round(target / 60, 1),
        "rest_recommend_level": "休息不足干预",
        "rest_recommendation": f"本次休息未达到建议时长，还差 {format_duration(remaining)}。建议继续停车恢复或换人驾驶。",
        "rest_recommend_reason": "停车前存在疲劳/注意力风险证据，未达到建议休息时长就恢复驾驶，系统保守提示。",
        "payload": {
            "rest_interruption": True,
            "remaining_seconds": remaining,
            "target_seconds": target,
        },
    }
    return event


def as_float(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Local dashboard for fatigue alert telemetry.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host. Use 0.0.0.0 only on a trusted LAN.")
    parser.add_argument("--port", type=int, default=8765, help="HTTP port.")
    parser.add_argument("--log", default="cloud_alert_demo_events.jsonl", help="JSONL event log path.")
    parser.add_argument("--max-events", type=int, default=300, help="Maximum events kept in memory.")
    return parser.parse_args()


class EventStore:
    def __init__(self, log_path: Path, max_events: int):
        self.log_path = log_path
        self.events: deque[dict] = deque(maxlen=max_events)
        self.lock = threading.Lock()
        self.next_id = 1
        self.load_existing()

    def read_log_events(self, limit: int | None = None) -> list[dict]:
        if not self.log_path.exists():
            return []
        try:
            lines = self.log_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            return []
        if limit is not None and limit > 0:
            lines = lines[-limit:]
        events: list[dict] = []
        for line in lines:
            line = line.strip().lstrip("\ufeff")
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                events.append(item)
        return events

    def load_existing(self) -> None:
        items = self.read_log_events()
        for item in items[-self.events.maxlen :]:
            self.events.append(item)
        for item in items:
            self.next_id = max(self.next_id, int(item.get("id", 0) or 0) + 1)

    def add(self, payload: dict, event_type: str, source_path: str) -> dict:
        stage = str(payload.get("alert_stage") or "正常监测")
        fatigue_score = as_float(payload.get("fatigue_score", payload.get("display_fatigue_score", 0.0)))
        attention_score = as_float(payload.get("attention_risk_score", payload.get("danger_behavior_score", 0.0)))
        is_driver_switch = payload.get("event_kind") == "driver_switch" or bool(payload.get("driver_switch"))
        driver_switch_archive_note = payload.get("driver_switch_archive_note") or (
            "检测到驾驶人员更换，上一位驾驶信息和记录已自动保存，现在开启新驾驶记录"
            if is_driver_switch
            else "-"
        )
        is_alert = event_type == "alert" or stage in ALERT_STAGES
        if fatigue_score >= 0.8 or str(payload.get("fatigue_level")) in {"SEVERE", "重度疲劳"}:
            is_alert = True

        event = {
            "id": self.next_id,
            "received_at": now_text(),
            "type": "driver_switch" if is_driver_switch else "alert" if is_alert else "telemetry",
            "source_path": source_path,
            "driver": payload.get("driver") or payload.get("driver_name") or "未识别",
            "driver_id": payload.get("driver_id"),
            "driver_session_id": payload.get("driver_session_id"),
            "driver_status": payload.get("driver_status") or "-",
            "event_kind": payload.get("event_kind") or "-",
            "driver_switch": bool(is_driver_switch),
            "driver_embedding_distance": payload.get("driver_embedding_distance"),
            "driver_embedding_margin": payload.get("driver_embedding_margin"),
            "driver_appearance_distance": payload.get("driver_appearance_distance"),
            "driver_combined_distance": payload.get("driver_combined_distance"),
            "current_driver_landmark_distance": payload.get("current_driver_landmark_distance"),
            "current_driver_appearance_distance": payload.get("current_driver_appearance_distance"),
            "current_driver_combined_distance": payload.get("current_driver_combined_distance"),
            "current_driver_strict_match": payload.get("current_driver_strict_match"),
            "current_driver_weak_match": payload.get("current_driver_weak_match"),
            "driver_switch_candidate": payload.get("driver_switch_candidate"),
            "driver_switch_candidate_reason": payload.get("driver_switch_candidate_reason") or "-",
            "driver_switch_confirm_frames": payload.get("driver_switch_confirm_frames"),
            "driver_switch_confirm_target_frames": payload.get("driver_switch_confirm_target_frames"),
            "old_driver": payload.get("old_driver") or "-",
            "old_driver_id": payload.get("old_driver_id"),
            "old_driver_session_id": payload.get("old_driver_session_id") or "-",
            "old_drive_start_time": payload.get("old_drive_start_time") or "-",
            "old_drive_end_time": payload.get("old_drive_end_time") or "-",
            "old_drive_duration_seconds": payload.get("old_drive_duration_seconds"),
            "old_drive_duration_text": payload.get("old_drive_duration_text") or "-",
            "new_driver": payload.get("new_driver") or payload.get("driver") or "-",
            "new_driver_id": payload.get("new_driver_id") or payload.get("driver_id"),
            "new_driver_session_id": payload.get("new_driver_session_id") or payload.get("driver_session_id") or "-",
            "new_drive_start_time": payload.get("new_drive_start_time") or payload.get("current_drive_start_time") or "-",
            "new_previous_drive_end_time": payload.get("new_previous_drive_end_time") or payload.get("previous_drive_end_time") or "-",
            "driver_switch_reason": payload.get("driver_switch_reason") or "-",
            "driver_switch_archive_note": driver_switch_archive_note,
	            "fatigue_level": payload.get("fatigue_level") or "UNKNOWN",
            "fatigue_score": round(fatigue_score, 3),
            "eye_closing_velocity": payload.get("eye_closing_velocity"),
            "eye_reopening_velocity": payload.get("eye_reopening_velocity"),
            "slow_eye_event_score": payload.get("slow_eye_event_score"),
            "slow_eye_event_reason": payload.get("slow_eye_event_reason") or "-",
            "yawn_lifecycle_valid": payload.get("yawn_lifecycle_valid"),
            "yawn_lifecycle_score": payload.get("yawn_lifecycle_score"),
            "yawn_lifecycle_reason": payload.get("yawn_lifecycle_reason") or "-",
            "yawn_peak_ratio": payload.get("yawn_peak_ratio"),
            "evidence_short_score": payload.get("evidence_short_score"),
            "evidence_mid_score": payload.get("evidence_mid_score"),
            "evidence_long_score": payload.get("evidence_long_score"),
            "evidence_combined_score": payload.get("evidence_combined_score"),
            "evidence_level": payload.get("evidence_level") or "-",
            "evidence_reason": payload.get("evidence_reason") or "-",
            "alert_stage": stage,
            "attention_level": payload.get("attention_level") or payload.get("danger_behavior_level") or "未提供",
            "attention_risk_score": round(attention_score, 3),
            "dual_risk_state": payload.get("dual_risk_state") or payload.get("dual_risk_reason") or "-",
            "previous_drive_end_time": payload.get("previous_drive_end_time") or "-",
            "current_drive_start_time": payload.get("current_drive_start_time") or "-",
            "current_drive_duration_text": payload.get("current_drive_duration_text") or "-",
            "occlusion_state": payload.get("occlusion_state") or "-",
            "eye_diagnostic_text": payload.get("eye_diagnostic_text") or "-",
            "perclos20": payload.get("perclos20"),
            "perclos60": payload.get("perclos60"),
            "perclos_adaptive": payload.get("perclos_adaptive"),
            "continuous_eye_close_seconds": payload.get("continuous_eye_close_seconds"),
            "blink_rate": payload.get("blink_rate"),
            "yawn_rate": payload.get("yawn_rate"),
            "microsleep_rate": payload.get("microsleep_rate"),
            "nod_rate": payload.get("nod_rate"),
            "drowsy_nod_rate": payload.get("drowsy_nod_rate"),
            "gaze_state": payload.get("gaze_state"),
            "gaze_away_duration": payload.get("gaze_away_duration"),
            "pose_state": payload.get("pose_state"),
            "head_down_context": payload.get("head_down_context"),
            "head_down_class": payload.get("head_down_class") or "-",
            "head_down_reason": payload.get("head_down_reason") or payload.get("head_down_context_reason") or "-",
            "head_down_separation_rule": payload.get("head_down_separation_rule") or "-",
            "handling_suggestion": payload.get("handling_suggestion") or "-",
            "pre_drive_state_available": payload.get("pre_drive_state_available"),
            "pre_drive_risk_score": payload.get("pre_drive_risk_score"),
            "pre_drive_risk_level": payload.get("pre_drive_risk_level") or "-",
            "pre_drive_summary": payload.get("pre_drive_summary") or "-",
            "pre_drive_suggestion": payload.get("pre_drive_suggestion") or "-",
            "external_behavior_available": payload.get("external_behavior_available"),
            "external_behavior_fresh": payload.get("external_behavior_fresh"),
            "external_behavior_source": payload.get("external_behavior_source") or "-",
            "external_behavior_age_seconds": payload.get("external_behavior_age_seconds"),
            "external_behavior_summary": payload.get("external_behavior_summary") or "-",
            "external_phone_detected": payload.get("external_phone_detected"),
            "external_driver_absent": payload.get("external_driver_absent"),
            "external_body_slump": payload.get("external_body_slump"),
            "external_mask_detected": payload.get("external_mask_detected"),
            "external_sunglasses_detected": payload.get("external_sunglasses_detected"),
            "external_seatbelt_detected": payload.get("external_seatbelt_detected"),
            "evidence_package_path": payload.get("evidence_package_path") or "-",
            "left_ear": payload.get("left_ear"),
            "right_ear": payload.get("right_ear"),
            "mouth_open_ratio": payload.get("mouth_open_ratio"),
            "mouth_threshold": payload.get("mouth_threshold"),
            "eye_confidence": payload.get("eye_confidence"),
            "mouth_confidence": payload.get("mouth_confidence"),
            "monitor_confidence": payload.get("monitor_confidence"),
            "rest_mode_active": payload.get("rest_mode_active"),
            "rest_mode_source": payload.get("rest_mode_source"),
            "rest_duration_seconds": payload.get("rest_duration_seconds"),
            "rest_duration_text": payload.get("rest_duration_text") or "-",
            "driving_state": payload.get("driving_state") or "-",
            "effective_rest_state": payload.get("effective_rest_state") or "-",
            "rest_note": payload.get("rest_note") or "-",
            "rest_state_machine": payload.get("rest_state_machine") or "-",
            "rest_state_text": payload.get("rest_state_text") or payload.get("effective_rest_state") or "-",
            "rest_behavior": payload.get("rest_behavior") or "-",
            "rest_quality": payload.get("rest_quality") or "-",
            "rest_progress_text": payload.get("rest_progress_text") or "-",
            "rest_recommend_level": payload.get("rest_recommend_level") or "-",
            "rest_recommend_minutes": payload.get("rest_recommend_minutes"),
            "rest_recommend_seconds": payload.get("rest_recommend_seconds"),
            "rest_recommendation": payload.get("rest_recommendation") or "-",
            "rest_recommend_reason": payload.get("rest_recommend_reason") or "-",
            "pre_rest_snapshot_time": payload.get("pre_rest_snapshot_time") or "-",
            "pre_rest_fatigue_level": payload.get("pre_rest_fatigue_level") or "-",
            "pre_rest_visual_score": payload.get("pre_rest_visual_score"),
            "pre_rest_attention_score": payload.get("pre_rest_attention_score"),
            "pre_rest_perclos20": payload.get("pre_rest_perclos20"),
            "pre_rest_perclos60": payload.get("pre_rest_perclos60"),
            "pre_rest_eye_close_seconds": payload.get("pre_rest_eye_close_seconds"),
            "pre_rest_yawn_rate": payload.get("pre_rest_yawn_rate"),
            "pre_rest_drowsy_nod_rate": payload.get("pre_rest_drowsy_nod_rate"),
            "pre_rest_risk_integrator": payload.get("pre_rest_risk_integrator"),
            "fatigue_candidate_level": payload.get("fatigue_candidate_level") or "-",
            "instant_fatigue_level": payload.get("instant_fatigue_level") or "-",
            "severity_explain": payload.get("severity_explain") or "-",
            "visual_fatigue_score": payload.get("visual_fatigue_score"),
            "risk_integrator": payload.get("risk_integrator"),
            "payload": {key: payload.get(key) for key in DEFAULT_FIELDS if key in payload},
        }

        with self.lock:
            self.next_id += 1
            self.events.append(event)
            if event.get("driver") and event.get("driver") != "未识别":
                LAST_DRIVER_EVENT.clear()
                LAST_DRIVER_EVENT.update(
                    {
                        "driver": event.get("driver"),
                        "driver_id": event.get("driver_id"),
                        "current_drive_start_time": event.get("current_drive_start_time"),
                        "current_drive_duration_text": event.get("current_drive_duration_text"),
                    }
                )
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                needs_bom = not self.log_path.exists() or self.log_path.stat().st_size == 0
                with self.log_path.open("ab") as fh:
                    if needs_bom:
                        fh.write(b"\xef\xbb\xbf")
                    fh.write((json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"))
            except OSError:
                event["log_error"] = True
        return event

    def add_system_event(self, event: dict) -> dict:
        with self.lock:
            event = dict(event)
            event["id"] = self.next_id
            self.next_id += 1
            self.events.append(event)
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                needs_bom = not self.log_path.exists() or self.log_path.stat().st_size == 0
                with self.log_path.open("ab") as fh:
                    if needs_bom:
                        fh.write(b"\xef\xbb\xbf")
                    fh.write((json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"))
            except OSError:
                event["log_error"] = True
        return event

    def list_recent(self, limit: int = 80) -> list[dict]:
        with self.lock:
            items = list(self.events)[-limit:]
        items.reverse()
        return items

    def list_history(self, limit: int = 5000) -> list[dict]:
        limit = max(1, min(limit, 50000))
        items = self.read_log_events(limit)
        items.reverse()
        return items

    def stats(self) -> dict:
        with self.lock:
            events = list(self.events)
        return {
            "total": len(events),
            "alerts": sum(1 for item in events if item.get("type") == "alert"),
            "telemetry": sum(1 for item in events if item.get("type") == "telemetry"),
            "latest": events[-1] if events else None,
            "log_path": str(self.log_path),
        }

    def clear(self) -> None:
        with self.lock:
            self.events.clear()


def dashboard_html() -> str:
    return r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>疲劳驾驶本机云端模拟看板</title>
  <style>
    :root {
      --bg0: #070b12;
      --bg1: #0c1422;
      --panel: rgba(10, 18, 31, .82);
      --panel-strong: rgba(13, 24, 41, .94);
      --line: rgba(151, 176, 210, .18);
      --line-strong: rgba(125, 211, 252, .42);
      --text: #eaf2ff;
      --muted: #91a5c2;
      --normal: #31d17d;
      --mild: #c4a7ff;
      --moderate: #ffd23f;
      --severe: #ff4d57;
      --limited: #7aa7c7;
      --cyan: #46d5ff;
      --ink: #08111d;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
      color: var(--text);
      background:
        radial-gradient(circle at 10% 8%, rgba(70, 213, 255, .18), transparent 24rem),
        radial-gradient(circle at 86% 12%, rgba(255, 77, 87, .15), transparent 22rem),
        linear-gradient(120deg, var(--bg0) 0%, var(--bg1) 52%, #060a12 100%);
      min-height: 100vh;
      height: 100vh;
      overflow-x: hidden;
      overflow-y: hidden;
    }
    body::before {
      content: "";
      position: fixed;
      inset: 0;
      pointer-events: none;
      background:
        linear-gradient(rgba(255,255,255,.035) 1px, transparent 1px),
        linear-gradient(90deg, rgba(255,255,255,.025) 1px, transparent 1px);
      background-size: 44px 44px;
      mask-image: radial-gradient(circle at center, black, transparent 78%);
    }
    header {
      position: relative;
      padding: 16px 30px 10px;
      border-bottom: 1px solid var(--line);
    }
    .eyebrow {
      color: var(--cyan);
      font-size: 11px;
      letter-spacing: .22em;
      text-transform: uppercase;
      margin-bottom: 5px;
    }
    h1 {
      margin: 0 0 6px;
      font-size: clamp(28px, 3.2vw, 48px);
      line-height: 1.04;
      letter-spacing: .02em;
      font-weight: 900;
    }
    .sub {
      color: #a9bfda;
      line-height: 1.45;
      max-width: 980px;
      font-size: 14px;
    }
    .metrics {
      display: grid;
      grid-template-columns: repeat(4, minmax(150px, 1fr));
      gap: 10px;
      padding: 12px 30px 6px;
    }
    .stat, .panel, .alert-card {
      background: linear-gradient(150deg, rgba(13, 24, 41, .92), rgba(7, 13, 24, .80));
      border: 1px solid var(--line);
      border-radius: 24px;
      box-shadow: 0 24px 80px rgba(0, 0, 0, .30);
      backdrop-filter: blur(14px);
    }
    .stat { padding: 10px 14px; position: relative; overflow: hidden; border-radius: 18px; }
    .stat::after {
      content: "";
      position: absolute;
      left: 0;
      right: 0;
      bottom: 0;
      height: 3px;
      background: linear-gradient(90deg, transparent, var(--risk), transparent);
      opacity: .72;
    }
    .stat .label { color: var(--muted); font-size: 12px; }
    .stat .value { font-size: 24px; font-weight: 900; margin-top: 4px; letter-spacing: .02em; }
    main { padding: 6px 30px 18px; height: calc(100vh - 166px); }
    .toolbar {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      align-items: center;
      margin: 4px 0 8px;
      color: var(--muted);
      font-size: 12px;
    }
    .actions {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      justify-content: flex-end;
    }
    .clear-btn {
      border: 1px solid rgba(255, 210, 63, .48);
      border-radius: 999px;
      background: rgba(255, 210, 63, .10);
      color: #ffe58f;
      padding: 6px 10px;
      font-size: 11px;
      cursor: pointer;
      transition: border-color .16s ease, background .16s ease, transform .16s ease;
    }
    .clear-btn:hover {
      border-color: rgba(255, 210, 63, .88);
      background: rgba(255, 210, 63, .18);
      transform: translateY(-1px);
    }
    .clear-btn:disabled {
      cursor: wait;
      opacity: .6;
      transform: none;
    }
    .rest-btn {
      border-color: rgba(70, 213, 255, .52);
      background: rgba(70, 213, 255, .10);
      color: #b9f4ff;
    }
    .rest-btn.active {
      border-color: rgba(49, 209, 125, .90);
      background: rgba(49, 209, 125, .20);
      color: #caffdf;
      box-shadow: 0 0 26px rgba(49, 209, 125, .18);
    }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 6px 10px;
      border-radius: 999px;
      background: rgba(70, 213, 255, .10);
      border: 1px solid rgba(70, 213, 255, .28);
      color: #c7e9ff;
    }
    .risk-strip {
      position: relative;
      height: 8px;
      border-radius: 999px;
      background: rgba(148, 163, 184, .14);
      border: 1px solid rgba(148, 163, 184, .14);
      overflow: hidden;
      margin-bottom: 10px;
    }
    .risk-strip > span {
      display: block;
      width: var(--risk-width, 0%);
      height: 100%;
      border-radius: inherit;
      background: linear-gradient(90deg, rgba(255,255,255,.25), var(--risk));
      box-shadow: 0 0 28px color-mix(in srgb, var(--risk) 70%, transparent);
      transition: width .45s ease, background .45s ease;
    }
    .dashboard {
      display: grid;
      grid-template-columns: minmax(360px, .95fr) minmax(420px, 1.05fr);
      gap: 14px;
      align-items: start;
    }
    .panel {
      padding: 14px;
      min-height: 0;
      height: calc(100vh - 232px);
      overflow: hidden;
      border-color: color-mix(in srgb, var(--risk) 45%, var(--line));
      border-radius: 20px;
    }
    .panel-title {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      align-items: center;
      margin-bottom: 10px;
    }
    .panel-title h2 {
      margin: 0;
      font-size: 18px;
      letter-spacing: .04em;
    }
    .tag {
      padding: 5px 9px;
      border-radius: 999px;
      color: var(--ink);
      background: var(--risk);
      font-weight: 900;
      font-size: 12px;
      white-space: nowrap;
    }
    .live-hero {
      border-radius: 22px;
      padding: 11px 12px;
      background:
        radial-gradient(circle at 82% 18%, color-mix(in srgb, var(--risk) 25%, transparent), transparent 16rem),
        rgba(4, 9, 17, .56);
      border: 1px solid color-mix(in srgb, var(--risk) 38%, rgba(148, 163, 184, .16));
      margin-bottom: 8px;
    }
    .risk-label { color: var(--muted); font-size: 12px; margin-bottom: 6px; }
    .risk-value {
      display: flex;
      align-items: end;
      gap: 10px;
      flex-wrap: wrap;
    }
    .risk-score {
      font-size: clamp(34px, 4.5vw, 58px);
      line-height: .88;
      font-weight: 950;
      color: var(--risk);
      text-shadow: 0 0 34px color-mix(in srgb, var(--risk) 55%, transparent);
      font-variant-numeric: tabular-nums;
    }
    .risk-name {
      font-size: 16px;
      font-weight: 900;
      margin-bottom: 5px;
    }
    .kv {
      display: grid;
      grid-template-columns: 110px 1fr;
      gap: 8px;
      padding: 5px 0;
      border-top: 1px dashed rgba(148, 163, 184, .16);
      font-size: 12px;
    }
    .kv:first-child { border-top: 0; }
    .k { color: var(--muted); }
    .v { color: var(--text); overflow-wrap: anywhere; font-weight: 700; }
    .v.risk { color: var(--risk); }
    .explain {
      margin-top: 6px;
      padding: 8px;
      border-radius: 16px;
      background: rgba(255,255,255,.045);
      border: 1px solid rgba(255,255,255,.075);
    }
    .explain-title {
      color: #dceaff;
      font-weight: 900;
      font-size: 13px;
      margin-bottom: 6px;
      display: flex;
      justify-content: space-between;
      gap: 8px;
    }
    .factor {
      display: grid;
      grid-template-columns: 74px 1fr 38px;
      align-items: center;
      gap: 8px;
      margin: 4px 0;
      font-size: 12px;
    }
    .factor-name { color: var(--muted); }
    .factor-track {
      height: 6px;
      border-radius: 999px;
      background: rgba(148, 163, 184, .14);
      overflow: hidden;
    }
    .factor-fill {
      width: var(--factor-width, 0%);
      height: 100%;
      border-radius: inherit;
      background: var(--factor-color, var(--risk));
      box-shadow: 0 0 18px color-mix(in srgb, var(--factor-color, var(--risk)) 45%, transparent);
    }
    .factor-value {
      color: #d8e7fb;
      text-align: right;
      font-variant-numeric: tabular-nums;
    }
    .rest-box {
      margin: 8px 0;
      padding: 10px;
      border-radius: 18px;
      background:
        linear-gradient(135deg, rgba(49, 209, 125, .12), rgba(70, 213, 255, .07)),
        rgba(255,255,255,.04);
      border: 1px solid rgba(125, 255, 190, .20);
    }
    .rest-box.warn {
      background:
        linear-gradient(135deg, rgba(255, 210, 63, .13), rgba(255, 77, 87, .08)),
        rgba(255,255,255,.04);
      border-color: rgba(255, 210, 63, .25);
    }
    .rest-head {
      display: flex;
      justify-content: space-between;
      gap: 8px;
      align-items: center;
      margin-bottom: 7px;
    }
    .rest-title {
      font-weight: 950;
      color: #e9fff4;
      font-size: 13px;
    }
    .rest-state-pill {
      padding: 4px 8px;
      border-radius: 999px;
      color: #06101a;
      background: #9fffd0;
      font-weight: 950;
      font-size: 11px;
      white-space: nowrap;
    }
    .rest-grid {
      display: grid;
      grid-template-columns: 82px 1fr;
      gap: 5px 8px;
      font-size: 12px;
    }
    .rest-grid .rk { color: var(--muted); }
    .rest-grid .rv { color: var(--text); font-weight: 750; overflow-wrap: anywhere; }
    .alert-list {
      display: grid;
      gap: 8px;
      max-height: calc(100vh - 292px);
      overflow: auto;
      padding-right: 4px;
    }
    .alert-card {
      padding: 11px 12px;
      border-color: color-mix(in srgb, var(--card-risk) 52%, var(--line));
      background:
        linear-gradient(135deg, color-mix(in srgb, var(--card-risk) 18%, transparent), rgba(8, 14, 25, .90)),
        rgba(8, 14, 25, .9);
    }
    .alert-card .topline {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      align-items: center;
      margin-bottom: 8px;
    }
    .badge {
      padding: 4px 8px;
      border-radius: 999px;
      background: color-mix(in srgb, var(--card-risk) 18%, transparent);
      border: 1px solid color-mix(in srgb, var(--card-risk) 55%, transparent);
      color: var(--card-risk);
      font-weight: 900;
      font-size: 12px;
    }
    .time { color: var(--muted); font-size: 12px; }
    .alert-grid {
      display: grid;
      grid-template-columns: 90px 1fr;
      gap: 5px 8px;
      font-size: 12px;
    }
    .advice {
      margin-top: 8px;
      padding: 7px 9px;
      border-radius: 12px;
      background: rgba(255,255,255,.055);
      color: #d9e7fb;
      border: 1px solid rgba(255,255,255,.08);
      font-size: 12px;
    }
    .flow {
      margin-top: 8px;
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 6px;
    }
    .flow-step {
      padding: 7px;
      border-radius: 12px;
      background: rgba(70, 213, 255, .07);
      border: 1px solid rgba(70, 213, 255, .16);
      color: #cfeaff;
      font-size: 11px;
      line-height: 1.35;
    }
    .recovery-panel {
      display: grid;
      gap: 9px;
    }
    #alertList .recovery-panel {
      padding-right: 4px;
    }
    .recovery-hero {
      position: relative;
      display: grid;
      grid-template-columns: 108px 1fr;
      gap: 12px;
      align-items: center;
      padding: 12px;
      border-radius: 22px;
      background:
        radial-gradient(circle at 92% 8%, color-mix(in srgb, var(--risk) 24%, transparent), transparent 13rem),
        linear-gradient(135deg, rgba(49, 209, 125, .12), rgba(70, 213, 255, .08));
      border: 1px solid color-mix(in srgb, var(--risk) 45%, rgba(255,255,255,.10));
      overflow: hidden;
    }
    .recovery-ring {
      width: 96px;
      height: 96px;
      border-radius: 50%;
      display: grid;
      place-items: center;
      background:
        conic-gradient(var(--risk) var(--rest-pct, 0%), rgba(148, 163, 184, .18) 0),
        radial-gradient(circle at center, rgba(9, 16, 29, .96) 57%, transparent 58%);
      box-shadow: 0 0 34px color-mix(in srgb, var(--risk) 26%, transparent);
    }
    .recovery-ring span {
      font-size: 22px;
      font-weight: 950;
      color: var(--text);
      font-variant-numeric: tabular-nums;
    }
    .recovery-title {
      font-size: 18px;
      font-weight: 950;
      color: #f4fbff;
      margin-bottom: 4px;
    }
    .recovery-sub {
      color: #b7cbe4;
      font-size: 12px;
      line-height: 1.5;
    }
    .recovery-plan {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 7px;
    }
    .plan-step, .snapshot-card, .quality-card {
      padding: 9px;
      border-radius: 16px;
      background: rgba(255,255,255,.045);
      border: 1px solid rgba(255,255,255,.08);
      min-width: 0;
    }
    .plan-step b, .snapshot-card b, .quality-card b {
      display: block;
      color: #f2f8ff;
      font-size: 12px;
      margin-bottom: 4px;
    }
    .plan-step span, .snapshot-card span, .quality-card span {
      display: block;
      color: #a9bdd6;
      font-size: 11px;
      line-height: 1.35;
    }
    .mode-grid {
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 6px;
    }
    .mode-btn {
      border: 1px solid rgba(148, 163, 184, .22);
      border-radius: 15px;
      background: rgba(10, 18, 31, .76);
      color: #dceaff;
      padding: 8px 7px;
      min-height: 58px;
      cursor: pointer;
      text-align: left;
      transition: border-color .16s ease, background .16s ease, transform .16s ease;
    }
    .mode-btn:hover {
      border-color: color-mix(in srgb, var(--risk) 70%, white 10%);
      background: rgba(255,255,255,.07);
      transform: translateY(-1px);
    }
    .mode-btn.active {
      border-color: var(--risk);
      background: color-mix(in srgb, var(--risk) 18%, rgba(10, 18, 31, .82));
      box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--risk) 35%, transparent);
    }
    .mode-btn strong {
      display: block;
      font-size: 12px;
      margin-bottom: 3px;
    }
    .mode-btn small {
      display: block;
      color: #95abc7;
      font-size: 10px;
      line-height: 1.25;
    }
    .snapshot-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 7px;
    }
    .rest-timeline {
      display: grid;
      grid-template-columns: repeat(5, 1fr);
      gap: 5px;
      align-items: stretch;
    }
    .timeline-node {
      padding: 7px 6px;
      border-radius: 14px;
      background: rgba(148, 163, 184, .08);
      border: 1px solid rgba(148, 163, 184, .16);
      color: #a9bdd6;
      font-size: 10px;
      text-align: center;
      line-height: 1.3;
    }
    .timeline-node.active {
      color: #07111d;
      background: var(--risk);
      border-color: var(--risk);
      font-weight: 950;
    }
    .research-note {
      padding: 8px 10px;
      border-radius: 15px;
      background: rgba(70, 213, 255, .07);
      border: 1px solid rgba(70, 213, 255, .15);
      color: #cfeaff;
      font-size: 11px;
      line-height: 1.45;
    }
    .quality-pill {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-width: 54px;
      padding: 3px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 950;
      color: #07111d;
      background: var(--quality-color, #7aa7c7);
    }
    .rest-evidence-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 6px;
      margin-top: 8px;
    }
    .rest-evidence {
      padding: 7px 8px;
      border-radius: 13px;
      background: rgba(255,255,255,.045);
      border: 1px solid rgba(255,255,255,.08);
      min-width: 0;
    }
    .rest-evidence b {
      display: block;
      color: #f2f8ff;
      font-size: 11px;
      margin-bottom: 3px;
    }
    .rest-evidence span {
      display: block;
      color: #9fb4d1;
      font-size: 11px;
      line-height: 1.32;
      overflow-wrap: anywhere;
    }
    .recovery-meter {
      height: 7px;
      border-radius: 999px;
      background: rgba(148, 163, 184, .15);
      border: 1px solid rgba(148, 163, 184, .12);
      overflow: hidden;
      margin-top: 7px;
    }
    .recovery-meter span {
      display: block;
      width: var(--meter-width, 0%);
      height: 100%;
      border-radius: inherit;
      background: linear-gradient(90deg, color-mix(in srgb, var(--quality-color, var(--risk)) 55%, white 8%), var(--quality-color, var(--risk)));
      transition: width .45s ease;
    }
    .mode-live-card {
      padding: 10px;
      border-radius: 17px;
      background:
        linear-gradient(135deg, color-mix(in srgb, var(--quality-color, var(--risk)) 12%, transparent), rgba(255,255,255,.04));
      border: 1px solid color-mix(in srgb, var(--quality-color, var(--risk)) 30%, rgba(255,255,255,.08));
    }
    .mode-live-card .row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 6px;
    }
    .mode-live-card b {
      color: #f3f8ff;
      font-size: 13px;
    }
    .mode-live-card p {
      margin: 0;
      color: #a9bdd8;
      font-size: 11px;
      line-height: 1.45;
    }
    .breath-cue {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      color: #dff6ff;
      font-size: 11px;
      font-weight: 800;
    }
    .breath-dot {
      width: 12px;
      height: 12px;
      border-radius: 50%;
      background: var(--quality-color, var(--risk));
      box-shadow: 0 0 18px color-mix(in srgb, var(--quality-color, var(--risk)) 70%, transparent);
    }
    @media (prefers-reduced-motion: no-preference) {
      .breath-dot { animation: breathe 6s ease-in-out infinite; }
      @keyframes breathe {
        0%, 100% { transform: scale(.72); opacity: .65; }
        45% { transform: scale(1.35); opacity: 1; }
        70% { transform: scale(1.05); opacity: .82; }
      }
    }
    .history-btn {
      border-color: rgba(196, 167, 255, .52);
      background: rgba(196, 167, 255, .12);
      color: #e4d7ff;
    }
    .intervention-banner {
      display: none;
      margin: 0 30px 10px;
      padding: 10px 14px;
      border-radius: 18px;
      background: linear-gradient(135deg, rgba(255, 138, 92, .18), rgba(255, 210, 63, .10));
      border: 1px solid rgba(255, 170, 110, .34);
      color: #ffe6c7;
      font-size: 13px;
      font-weight: 800;
    }
    .intervention-banner.show {
      display: block;
    }
    .modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 20;
      display: none;
      align-items: center;
      justify-content: center;
      padding: 24px;
      background: rgba(2, 6, 14, .72);
      backdrop-filter: blur(10px);
    }
    .modal-backdrop.show {
      display: flex;
    }
    .history-modal {
      width: min(1120px, 96vw);
      max-height: 86vh;
      overflow: hidden;
      border-radius: 26px;
      border: 1px solid rgba(196, 167, 255, .30);
      background:
        radial-gradient(circle at 80% 8%, rgba(196, 167, 255, .16), transparent 20rem),
        linear-gradient(150deg, rgba(13, 24, 41, .98), rgba(6, 11, 21, .98));
      box-shadow: 0 34px 120px rgba(0, 0, 0, .55);
    }
    .history-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      padding: 18px 20px 12px;
      border-bottom: 1px solid rgba(148, 163, 184, .14);
    }
    .history-head h3 {
      margin: 0;
      font-size: 22px;
    }
    .history-close {
      border: 1px solid rgba(148, 163, 184, .28);
      border-radius: 999px;
      background: rgba(255,255,255,.06);
      color: #e8f1ff;
      padding: 7px 11px;
      cursor: pointer;
    }
    .history-body {
      padding: 14px 18px 18px;
      overflow: auto;
      max-height: calc(86vh - 72px);
    }
    .history-filters {
      display: flex;
      gap: 8px;
      align-items: center;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }
    .driver-chip {
      border: 1px solid rgba(148, 163, 184, .22);
      border-radius: 999px;
      background: rgba(255,255,255,.05);
      color: #cbd8ee;
      padding: 6px 10px;
      cursor: pointer;
      font-size: 12px;
    }
    .driver-chip.active {
      border-color: var(--risk);
      background: color-mix(in srgb, var(--risk) 18%, rgba(255,255,255,.05));
      color: #f7fbff;
      font-weight: 900;
    }
    .history-list {
      display: grid;
      gap: 8px;
      max-height: calc(86vh - 178px);
      overflow: auto;
      padding-right: 4px;
    }
    .history-item {
      display: grid;
      grid-template-columns: 160px 1fr 120px;
      gap: 10px;
      align-items: start;
      padding: 12px 14px;
      border-radius: 18px;
      background: rgba(255,255,255,.045);
      border: 1px solid rgba(255,255,255,.075);
      font-size: 12px;
    }
    .history-item.history-focus {
      border-color: rgba(70, 213, 255, .85);
      background:
        linear-gradient(135deg, rgba(70, 213, 255, .16), rgba(49, 209, 125, .08)),
        rgba(255,255,255,.055);
      box-shadow: 0 0 0 1px rgba(70, 213, 255, .18), 0 18px 44px rgba(70, 213, 255, .16);
      animation: historyFocusPulse 1.2s ease-in-out 0s 3;
    }
    .history-item.history-focus .history-type {
      background: rgba(70, 213, 255, .18);
      color: #bff4ff;
    }
    .history-item b {
      color: #f4f8ff;
      font-size: 13px;
    }
    .history-meta {
      color: #9fb4cf;
      line-height: 1.45;
    }
    .history-type {
      justify-self: end;
      padding: 4px 8px;
      border-radius: 999px;
      background: rgba(196, 167, 255, .14);
      color: #d8c8ff;
      font-weight: 900;
      white-space: nowrap;
    }
    .session-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 6px;
      margin-top: 8px;
    }
    .session-metric {
      padding: 7px 8px;
      border-radius: 12px;
      background: rgba(255,255,255,.045);
      border: 1px solid rgba(255,255,255,.07);
      min-width: 0;
    }
    .session-metric b {
      display: block;
      font-size: 11px;
      color: #f4f8ff;
      margin-bottom: 3px;
    }
    .session-metric span {
      display: block;
      color: #9fb4cf;
      line-height: 1.3;
      overflow-wrap: anywhere;
    }
    .session-detail {
      margin-top: 8px;
      padding-top: 7px;
      border-top: 1px dashed rgba(148, 163, 184, .18);
      color: #aebfda;
      line-height: 1.45;
    }
    .session-focus-note {
      margin: 8px 0 0;
      padding: 8px 10px;
      border-radius: 12px;
      background: rgba(70, 213, 255, .13);
      border: 1px solid rgba(70, 213, 255, .30);
      color: #d6fbff;
      font-weight: 850;
      line-height: 1.45;
    }
    @keyframes historyFocusPulse {
      0%, 100% { transform: translateY(0); box-shadow: 0 0 0 1px rgba(70, 213, 255, .18), 0 18px 44px rgba(70, 213, 255, .16); }
      50% { transform: translateY(-2px); box-shadow: 0 0 0 2px rgba(70, 213, 255, .34), 0 22px 58px rgba(70, 213, 255, .24); }
    }
    .empty {
      text-align: center;
      color: var(--muted);
      border: 1px dashed rgba(148, 163, 184, .35);
      border-radius: 18px;
      padding: 28px 16px;
      background: rgba(15, 23, 42, .54);
    }
    body[data-risk="normal"] { --risk: var(--normal); }
    body[data-risk="mild"] { --risk: var(--mild); }
    body[data-risk="moderate"] { --risk: var(--moderate); }
    body[data-risk="severe"] { --risk: var(--severe); }
    body[data-risk="limited"] { --risk: var(--limited); }
    body.compact-view header { padding: 10px 28px 6px; }
    body.compact-view h1 { font-size: clamp(24px, 2.8vw, 40px); margin-bottom: 2px; }
    body.compact-view .sub { font-size: 12px; line-height: 1.25; max-width: 1160px; }
    body.compact-view .metrics { padding: 8px 28px 4px; gap: 8px; }
    body.compact-view .stat { padding: 8px 12px; border-radius: 16px; }
    body.compact-view .stat .value { font-size: 20px; margin-top: 2px; }
    body.compact-view main { padding: 4px 28px 10px; height: calc(100dvh - 126px); }
    body.compact-view .toolbar { margin: 2px 0 5px; font-size: 11px; }
    body.compact-view .clear-btn, body.compact-view .pill { padding: 5px 9px; font-size: 11px; }
    body.compact-view .intervention-banner { margin: 0 0 6px; padding: 7px 10px; font-size: 12px; border-radius: 14px; }
    body.compact-view .risk-strip { height: 6px; margin-bottom: 6px; }
    body.compact-view .dashboard { gap: 10px; }
    body.compact-view .panel { height: calc(100dvh - 198px); padding: 10px; border-radius: 18px; }
    body.compact-view .panel-title { margin-bottom: 6px; }
    body.compact-view .panel-title h2 { font-size: 16px; }
    body.compact-view .tag { padding: 4px 8px; font-size: 11px; }
    body.compact-view .live-hero { padding: 8px 10px; margin-bottom: 6px; border-radius: 18px; }
    body.compact-view .risk-label { font-size: 11px; margin-bottom: 4px; }
    body.compact-view .risk-score { font-size: clamp(30px, 3.8vw, 48px); }
    body.compact-view .risk-name { font-size: 14px; margin-bottom: 3px; }
    body.compact-view .kv { grid-template-columns: 86px 1fr; gap: 4px 6px; padding: 3px 0; font-size: 11px; }
    body.compact-view .rest-box { margin: 5px 0; padding: 7px; border-radius: 14px; }
    body.compact-view .rest-grid { grid-template-columns: 68px 1fr; gap: 3px 6px; font-size: 11px; }
    body.compact-view .explain { margin-top: 5px; padding: 7px; border-radius: 13px; }
    body.compact-view .factor { margin: 3px 0; font-size: 11px; grid-template-columns: 66px 1fr 32px; }
    body.compact-view .alert-list { max-height: calc(100dvh - 238px); gap: 8px; }
    body.compact-view .recovery-panel { gap: 9px; }
    body.compact-view .recovery-hero { grid-template-columns: 86px 1fr; gap: 10px; padding: 10px; border-radius: 19px; }
    body.compact-view .recovery-ring { width: 78px; height: 78px; }
    body.compact-view .recovery-ring span { font-size: 18px; }
    body.compact-view .recovery-title { font-size: 17px; margin-bottom: 3px; }
    body.compact-view .recovery-sub { font-size: 12px; line-height: 1.45; }
    body.compact-view .recovery-plan { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; }
    body.compact-view .plan-step, body.compact-view .snapshot-card, body.compact-view .quality-card { padding: 9px; border-radius: 15px; }
    body.compact-view .plan-step b, body.compact-view .snapshot-card b, body.compact-view .quality-card b { font-size: 12px; margin-bottom: 3px; }
    body.compact-view .plan-step span, body.compact-view .snapshot-card span, body.compact-view .quality-card span { font-size: 11px; line-height: 1.34; }
    body.compact-view .mode-grid { grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 6px; }
    body.compact-view .mode-btn { min-height: 58px; padding: 8px 7px; border-radius: 15px; }
    body.compact-view .mode-btn strong { font-size: 12px; margin-bottom: 3px; }
    body.compact-view .mode-btn small { font-size: 10px; line-height: 1.25; }
    body.compact-view .mode-live-card { padding: 10px; border-radius: 17px; }
    body.compact-view .mode-live-card .row { margin-bottom: 6px; }
    body.compact-view .mode-live-card b { font-size: 13px; }
    body.compact-view .mode-live-card p { font-size: 11px; line-height: 1.45; }
    body.compact-view .snapshot-grid { gap: 7px; }
    body.compact-view .rest-timeline { gap: 5px; }
    body.compact-view .timeline-node { padding: 7px 6px; border-radius: 14px; font-size: 10px; line-height: 1.3; }
    body.compact-view .research-note { display: block; }
    body.compact-view .history-modal { width: min(1120px, 96vw); max-height: 90dvh; }
    body.compact-view .history-head { padding: 14px 18px 10px; }
    body.compact-view .history-body { max-height: calc(90dvh - 62px); }
    @media (prefers-reduced-motion: no-preference) {
      .tag { animation: pulse 1.8s ease-in-out infinite; }
      @keyframes pulse {
        0%, 100% { box-shadow: 0 0 0 rgba(255,255,255,0); }
        50% { box-shadow: 0 0 28px color-mix(in srgb, var(--risk) 45%, transparent); }
      }
    }
    @media (max-width: 980px) {
      header, main { padding-left: 20px; padding-right: 20px; }
      .metrics { grid-template-columns: repeat(2, 1fr); padding-left: 20px; padding-right: 20px; }
      .dashboard { grid-template-columns: 1fr; }
    }
    @media (max-width: 560px) {
      .metrics { grid-template-columns: 1fr; }
      .kv, .alert-grid { grid-template-columns: 1fr; }
      .panel { padding: 16px; }
    }
  </style>
</head>
<body data-risk="limited" class="compact-view">
  <header>
    <div class="eyebrow">LOCAL CLOUD SIMULATION</div>
    <h1>疲劳驾驶本机云端模拟看板</h1>
    <div class="sub">
      当前只模拟本机云端/车队端接收页面。左侧展示驾驶端最新状态，右侧只展示预警事件；检测端通过 HTTP 上传实时状态和二级/三级预警。
    </div>
  </header>
  <section class="metrics">
    <div class="stat"><div class="label">接收总数</div><div class="value" id="total">0</div></div>
    <div class="stat"><div class="label">告警事件</div><div class="value" id="alerts">0</div></div>
    <div class="stat"><div class="label">实时状态</div><div class="value" id="telemetry">0</div></div>
    <div class="stat"><div class="label">看板状态</div><div class="value" id="status">连接中</div></div>
  </section>
  <main>
    <div class="toolbar">
      <span class="pill">本机接口 POST /api/telemetry 与 /api/alert</span>
      <div class="actions">
        <button class="clear-btn history-btn" id="historyBtn" type="button">查看历史记录</button>
        <button class="clear-btn rest-btn" id="restToggleBtn" type="button">模拟停车休息</button>
        <button class="clear-btn" id="clearDemoBtn" type="button">清空本次演示</button>
        <span id="updated">尚未刷新</span>
      </div>
    </div>
    <div id="interventionBanner" class="intervention-banner"></div>
    <div class="risk-strip"><span id="riskStrip"></span></div>
    <section class="dashboard">
      <section class="panel" id="livePanel">
        <div class="panel-title">
          <h2>驾驶端实时状态</h2>
          <span class="tag" id="liveTag">等待数据</span>
        </div>
        <div id="liveContent" class="empty">还没有收到实时状态。先运行检测程序。</div>
      </section>
      <section class="panel">
        <div class="panel-title">
          <h2 id="rightPanelTitle">云端预警事件</h2>
          <span class="tag" id="alertTag">0 条预警</span>
        </div>
        <div id="alertList" class="alert-list">
          <div class="empty">暂无二级/三级预警。出现中高风险时这里会独立记录。</div>
        </div>
      </section>
    </section>
  </main>
  <div id="historyModal" class="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="historyTitle">
    <section class="history-modal">
      <div class="history-head">
        <div>
          <h3 id="historyTitle">驾驶员驾驶会话记录</h3>
          <div class="time">按驾驶员聚合一次驾驶开始、停车休息、休息结束和干预结果</div>
        </div>
        <button class="history-close" id="historyCloseBtn" type="button">关闭</button>
      </div>
      <div class="history-body">
        <div id="historyFilters" class="history-filters"></div>
        <div id="historyList" class="history-list"></div>
      </div>
    </section>
  </div>
  <script>
    const liveContent = document.getElementById('liveContent');
    const alertList = document.getElementById('alertList');
    const liveTag = document.getElementById('liveTag');
    const alertTag = document.getElementById('alertTag');
    const rightPanelTitle = document.getElementById('rightPanelTitle');
    const riskStrip = document.getElementById('riskStrip');
    const clearDemoBtn = document.getElementById('clearDemoBtn');
    const historyBtn = document.getElementById('historyBtn');
    const historyModal = document.getElementById('historyModal');
    const historyCloseBtn = document.getElementById('historyCloseBtn');
    const historyFilters = document.getElementById('historyFilters');
    const historyList = document.getElementById('historyList');
    const interventionBanner = document.getElementById('interventionBanner');
    const restToggleBtn = document.getElementById('restToggleBtn');
    let restState = { enabled: false, duration_text: '00:00' };
    let cachedEvents = [];
    let cachedHistoryEvents = [];
    let selectedHistoryDriver = 'ALL';
    let latestInterventionId = null;
    let latestDriverSwitchId = null;
    let driverSwitchWatcherPrimed = false;
    let pendingHistoryFocus = null;
    const dashboardLoadedAtMs = Date.now();
    const text = (v) => (v === null || v === undefined || v === '') ? '-' : String(v);
    const esc = (v) => text(v).replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const safeToken = (v) => text(v).replace(/[^a-zA-Z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 96) || 'none';

    function valueOf(ev, key, fallback = '') {
      if (ev?.[key] !== null && ev?.[key] !== undefined && ev?.[key] !== '') return ev[key];
      if (ev?.payload && ev.payload[key] !== undefined && ev.payload[key] !== '') return ev.payload[key];
      return fallback;
    }

    function numericValue(ev, key, fallback = 0) {
      const value = Number(valueOf(ev, key, fallback));
      return Number.isFinite(value) ? value : fallback;
    }

    function hasRecoveredFace(ev) {
      if (!ev) return false;
      const confidence = numericValue(ev, 'monitor_confidence', 0);
      const currentVision = [
        text(valueOf(ev, 'occlusion_state')),
        text(valueOf(ev, 'occlusion_detail')),
        text(valueOf(ev, 'fusion_mode')),
        text(valueOf(ev, 'left_eye_state')),
        text(valueOf(ev, 'right_eye_state')),
        text(valueOf(ev, 'mouth_state')),
        text(valueOf(ev, 'mouth_valid')),
      ].join(' ');
      const limited = /无人脸|受限|UNKNOWN|NO_FACE|检测丢失|监测丢失/.test(currentVision);
      const hasFaceEvidence = confidence >= 0.55 || /EYE_MOUTH_VALID|EYE_VALID|MOUTH_VALID|FACE_VALID/.test(currentVision);
      const normalEvidence = /正常|睁眼|闭嘴|true|EYE_MOUTH_VALID|EYE_VALID|MOUTH_VALID/.test(currentVision);
      return hasFaceEvidence && normalEvidence && !limited;
    }

    function riskKey(ev) {
      const level = text(ev?.fatigue_level);
      const stage = text(ev?.alert_stage);
      const score = Number(ev?.fatigue_score || 0);
      if (ev?.rest_mode_active === true || ev?.rest_mode_active === 'true' || restState.enabled) return 'normal';
      if (/重度|SEVERE|三级/.test(level + stage) || score >= 0.80) return 'severe';
      if (/中度|MODERATE|二级/.test(level + stage) || score >= 0.55) return 'moderate';
      if (/轻度|MILD|一级/.test(level + stage) || score >= 0.25) return 'mild';
      if (!hasRecoveredFace(ev) && /无人脸|受限|UNKNOWN|NO_FACE/.test(level + stage + text(ev?.dual_risk_state))) return 'limited';
      return 'normal';
    }

    function riskName(key) {
      return { normal: '正常监测', mild: '轻度疲劳', moderate: '中度疲劳', severe: '重度疲劳', limited: '监测受限' }[key] || '监测受限';
    }

    function riskColor(key) {
      return { normal: '#31d17d', mild: '#c4a7ff', moderate: '#ffd23f', severe: '#ff4d57', limited: '#7aa7c7' }[key] || '#7aa7c7';
    }

    function advice(ev) {
      const key = riskKey(ev);
      if (key === 'severe') return '建议立即强提醒，并记录为重点预警事件。';
      if (key === 'moderate') return '建议语音提醒驾驶员，持续观察闭眼、哈欠和低头风险。';
      if (key === 'mild') return '建议保持监测，若风险持续上升再升级提醒。';
      if (key === 'limited') return '建议调整摄像头、光照或遮挡状态，当前不宜强行判定疲劳。';
      return '状态稳定，继续记录本次驾驶状态。';
    }

    function clamp01(v) {
      const n = Number(v || 0);
      if (!Number.isFinite(n)) return 0;
      return Math.max(0, Math.min(1, n));
    }

    function driveMinutes(ev) {
      const raw = text(ev?.current_drive_duration_text);
      const parts = raw.split(':').map(Number);
      if (parts.length === 2) return (parts[0] || 0) + (parts[1] || 0) / 60;
      if (parts.length === 3) return (parts[0] || 0) * 60 + (parts[1] || 0) + (parts[2] || 0) / 60;
      return 0;
    }

    function metric(ev, key, fallbackKey = null, fallbackValue = 0) {
      const primary = ev?.[key];
      if (primary !== null && primary !== undefined && primary !== '') return Number(primary) || 0;
      if (fallbackKey && ev?.payload && ev.payload[fallbackKey] !== undefined) return Number(ev.payload[fallbackKey]) || 0;
      if (ev?.payload && ev.payload[key] !== undefined) return Number(ev.payload[key]) || 0;
      return fallbackValue;
    }

    function label(ev, key, fallback = '-') {
      if (ev?.[key] !== null && ev?.[key] !== undefined && ev?.[key] !== '') return ev[key];
      if (ev?.payload && ev.payload[key] !== undefined && ev.payload[key] !== '') return ev.payload[key];
      return fallback;
    }

    function realMetricSummary(ev) {
      const leftEar = label(ev, 'left_ear');
      const rightEar = label(ev, 'right_ear');
      const mouthOpen = label(ev, 'mouth_open_ratio');
      return {
        perclos: `${metric(ev, 'perclos20').toFixed(2)} / ${metric(ev, 'perclos60').toFixed(2)}`,
        eyeClose: `${metric(ev, 'continuous_eye_close_seconds').toFixed(1)}s`,
        ear: `${text(leftEar)} / ${text(rightEar)}`,
        mouth: `${text(mouthOpen)} / 阈 ${text(label(ev, 'mouth_threshold'))}`,
        yawn: `${metric(ev, 'yawn_rate').toFixed(1)}/min`,
        nod: `${metric(ev, 'drowsy_nod_rate', 'nod_rate').toFixed(1)}/min`,
        evidence: `短${metric(ev, 'evidence_short_score').toFixed(2)} / 中${metric(ev, 'evidence_mid_score').toFixed(2)} / 长${metric(ev, 'evidence_long_score').toFixed(2)} / 综合${metric(ev, 'evidence_combined_score').toFixed(2)}`,
        eyeDynamics: `闭合速${metric(ev, 'eye_closing_velocity').toFixed(2)} / 复睁速${metric(ev, 'eye_reopening_velocity').toFixed(2)}，${text(label(ev, 'slow_eye_event_reason'))}`,
        yawnLifecycle: `${label(ev, 'yawn_lifecycle_valid') === true || label(ev, 'yawn_lifecycle_valid') === 'true' ? '完整过程' : '未确认'}，峰值${metric(ev, 'yawn_peak_ratio').toFixed(2)}，${text(label(ev, 'yawn_lifecycle_reason'))}`,
        rest: `${text(label(ev, 'driving_state', restState.enabled ? '停车休息模拟' : '驾驶监测'))}，休息 ${text(label(ev, 'rest_duration_text', restState.duration_text || '00:00'))}`,
      };
    }

    function contributionFactors(ev) {
      const perclos = Math.max(metric(ev, 'perclos20') / 0.35, metric(ev, 'perclos60') / 0.30, metric(ev, 'perclos_adaptive') / 0.32);
      const eyeClose = metric(ev, 'continuous_eye_close_seconds') / 6;
      const eye = clamp01(Math.max(perclos, eyeClose));
      const mouth = clamp01(Math.max(metric(ev, 'yawn_rate') / 3, metric(ev, 'mouth_open_ratio') / Math.max(0.01, metric(ev, 'mouth_threshold', null, 0.5)) - 1));
      const head = clamp01(Math.max(metric(ev, 'drowsy_nod_rate') / 2, metric(ev, 'nod_rate') / 4));
      const evidence = clamp01(metric(ev, 'evidence_combined_score'));
      const eyeDynamic = clamp01(metric(ev, 'slow_eye_event_score') / 0.12);
      const yawnLifecycle = clamp01(metric(ev, 'yawn_lifecycle_score') / 0.12);
      const attention = clamp01(Math.max(metric(ev, 'attention_risk_score'), metric(ev, 'gaze_away_duration') / 8));
      const monitor = clamp01(1 - Number(metric(ev, 'monitor_confidence', null, 0.8)));
      const occlusionScores = Math.max(
        metric(ev, 'mouth_occlusion_score'),
        metric(ev, 'left_eye_occlusion_score'),
        metric(ev, 'right_eye_occlusion_score'),
        /遮挡|受限|无人脸|UNKNOWN|NO_FACE/.test(text(ev?.occlusion_state) + text(ev?.fatigue_level)) ? .45 : 0
      );
      const occlusion = clamp01(Math.max(occlusionScores, monitor));
      return [
        ['眼部', eye, riskColor(riskKey(ev))],
        ['嘴部', mouth, '#ffb86b'],
        ['点头', head, '#ffd23f'],
        ['时序证据', evidence, '#9be7ff'],
        ['眼动过程', eyeDynamic, '#6ee7b7'],
        ['哈欠过程', yawnLifecycle, '#f0abfc'],
        ['注意力', attention, '#46d5ff'],
        ['遮挡', occlusion, '#7aa7c7'],
      ];
    }

    function contributionHtml(ev) {
      return `
        <div class="explain">
          <div class="explain-title">
            <span>多特征融合贡献</span>
            <span>可解释风险画像</span>
          </div>
          ${contributionFactors(ev).map(([name, value, color]) => `
            <div class="factor">
              <div class="factor-name">${esc(name)}</div>
              <div class="factor-track"><div class="factor-fill" style="--factor-width:${Math.round(value * 100)}%;--factor-color:${color}"></div></div>
              <div class="factor-value">${Math.round(value * 100)}</div>
            </div>`).join('')}
        </div>`;
    }

    function driverSwitchNoticeHtml(ev) {
      const active = ev?.driver_switch_notice_active === true || ev?.driver_switch_notice_active === 'true' || text(label(ev, 'driver_switch_notice', '')) !== '-';
      if (!active) return '';
      const payload = ev?.driver_switch_notice_payload || ev?.payload?.driver_switch_notice_payload || {};
      const detail = [
        `上一位 ${text(payload.old_driver || ev.old_driver || '-')}/ID=${text(payload.old_driver_id || ev.old_driver_id || '-')}`,
        `时长 ${text(payload.old_drive_duration_text || ev.old_drive_duration_text || '-')}`,
        `新驾驶员 ${text(payload.new_driver || ev.new_driver || ev.driver || '-')}/ID=${text(payload.new_driver_id || ev.new_driver_id || ev.driver_id || '-')}`,
        `开始 ${text(payload.new_drive_start_time || ev.new_drive_start_time || ev.current_drive_start_time || '-')}`,
      ].join('；');
      return `
        <div class="advice" style="border-color:rgba(70,213,255,.45);background:rgba(70,213,255,.12);color:#d9fbff">
          <strong>${esc(label(ev, 'driver_switch_notice', '检测到驾驶人员更换，上一位驾驶信息和记录已自动保存，现在开启新驾驶记录'))}</strong><br/>
          ${esc(detail)}
        </div>`;
    }

    function restMachineText(code) {
      return {
        DRIVING: 'DRIVING 驾驶中',
        PARKED_CANDIDATE: 'PARKED_CANDIDATE 刚停车',
        RESTING: 'RESTING 休息计时',
        VALID_REST: 'VALID_REST 有效休息',
        INVALID_REST: 'INVALID_REST 休息不足'
      }[text(code)] || text(code);
    }

    function restInfoHtml(ev) {
      const machine = text(label(ev, 'rest_state_machine', restState.enabled ? 'RESTING' : 'DRIVING'));
      const active = ev?.rest_mode_active === true || ev?.rest_mode_active === 'true' || restState.enabled || /REST|PARKED|INVALID/.test(machine);
      const warn = /INVALID|PARKED/.test(machine) || /重度|中度/.test(text(label(ev, 'pre_rest_fatigue_level')) + text(label(ev, 'rest_recommend_level')));
      if (!active && machine === 'DRIVING') {
        return `
          <div class="rest-box">
            <div class="rest-head">
              <div class="rest-title">停车休息判定</div>
              <div class="rest-state-pill">DRIVING</div>
            </div>
            <div class="rest-grid">
              <div class="rk">状态</div><div class="rv">驾驶监测中，休息模块等待停车信号</div>
              <div class="rk">依据</div><div class="rv">实物版可接 GPS/车速/熄火/实体按键；当前由网页按钮模拟</div>
            </div>
          </div>`;
      }
      return `
        <div class="rest-box ${warn ? 'warn' : ''}">
          <div class="rest-head">
            <div class="rest-title">实时恢复依据</div>
            <div class="rest-state-pill">${esc(restMachineText(machine))}</div>
          </div>
          ${restEvidenceMiniHtml(ev)}
        </div>`;
    }

    function restEvidenceMiniHtml(ev) {
      const elapsed = restSeconds(ev || {});
      const target = restTargetSeconds(ev || {});
      const quality = restQualityModel(ev || {}, elapsed, target);
      const pct = Math.round(Math.max(0, Math.min(100, quality.ratio * 100)));
      const mode = restState.mode || 'quiet';
      return `
          <div class="rest-grid">
            <div class="rk">计时</div><div class="rv">${esc(label(ev, 'rest_progress_text', metricsRestProgress(ev)))}</div>
            <div class="rk">模式</div><div class="rv">${esc(restState.mode_name || '安静闭眼')}，${esc(liveModeText(mode, quality))}</div>
            <div class="rk">质量</div><div class="rv"><span class="quality-pill" style="--quality-color:${quality.color}">${esc(quality.labelText)}</span> 还差 ${esc(formatRemain(quality.remaining))}</div>
            <div class="rk">停车前</div><div class="rv">${esc(label(ev, 'pre_rest_fatigue_level'))}，视觉${metric(ev, 'pre_rest_visual_score').toFixed(2)} / 注意${metric(ev, 'pre_rest_attention_score').toFixed(2)} / 积分${metric(ev, 'pre_rest_risk_integrator').toFixed(2)}</div>
            <div class="rk">依据</div><div class="rv">${esc(quality.evidence)}</div>
          </div>
          <div class="recovery-meter" style="--quality-color:${quality.color}"><span style="--meter-width:${pct}%"></span></div>
          <div class="rest-evidence-grid">
            <div class="rest-evidence"><b>检测行为</b><span>${esc(quality.behavior || label(ev, 'rest_behavior', '-'))}</span></div>
            <div class="rest-evidence"><b>回座复测</b><span>${pct >= 100 ? '建议回到镜头前复测 5-10 秒，再确认是否继续驾驶。' : '达到建议休息后再复测眼部、头姿和注意力。'}</span></div>
          </div>`;
    }

    function metricsRestProgress(ev) {
      const duration = label(ev, 'rest_duration_text', restState.duration_text || '00:00');
      const minutes = Number(label(ev, 'rest_recommend_minutes', 0)) || 0;
      return minutes > 0 ? `${duration}/${minutes}分钟` : `${duration}`;
    }

    function liveCard(ev) {
      const key = riskKey(ev);
      const score = Number(ev?.fatigue_score || 0);
      const visualScore = metric(ev, 'visual_fatigue_score', null, score);
      const metrics = realMetricSummary(ev);
      return `
        <div class="live-hero">
          <div class="risk-label">当前综合疲劳风险</div>
          <div class="risk-value">
            <div class="risk-score">${esc(score.toFixed(2))}</div>
            <div>
              <div class="risk-name">${esc(riskName(key))}</div>
              <div class="time">#${esc(ev.id)} 接收 ${esc(ev.received_at)}</div>
            </div>
          </div>
        </div>
        <div class="kv"><div class="k">驾驶员</div><div class="v">${esc(ev.driver)} / ID=${esc(ev.driver_id)}</div></div>
        ${driverSwitchNoticeHtml(ev)}
        <div class="kv"><div class="k">疲劳等级</div><div class="v risk" style="color:${riskColor(key)}">${esc(ev.fatigue_level)}</div></div>
        <div class="kv"><div class="k">预警阶段</div><div class="v">${esc(ev.alert_stage)}</div></div>
        <div class="kv"><div class="k">驾驶/休息</div><div class="v">${esc(metrics.rest)}</div></div>
        ${restInfoHtml(ev)}
        <div class="kv"><div class="k">实时/平滑</div><div class="v" style="color:${riskColor(key)}">实时 ${esc(metric(ev, 'raw_fatigue_score', null, visualScore).toFixed(2))} / 平滑 ${esc(visualScore.toFixed(2))} / 积分 ${esc(riskIntegratorLabel(ev))}</div></div>
        <div class="kv"><div class="k">注意力风险</div><div class="v">${esc(ev.attention_level)} / ${esc(ev.attention_risk_score)}，${esc(label(ev, 'attention_reason', '-'))}</div></div>
        <div class="kv"><div class="k">本次驾驶时长</div><div class="v">${esc(ev.current_drive_duration_text)}</div></div>
        <div class="kv"><div class="k">PERCLOS</div><div class="v">${esc(metrics.perclos)}（20s/60s），哈欠 ${esc(metrics.yawn)}</div></div>
        <div class="kv"><div class="k">多窗证据</div><div class="v">${esc(metrics.evidence)}，${esc(label(ev, 'evidence_level'))}，${esc(label(ev, 'evidence_reason'))}</div></div>
        <div class="kv"><div class="k">闭眼时长</div><div class="v">${esc(metrics.eyeClose)}，EAR ${esc(metrics.ear)}</div></div>
        <div class="kv"><div class="k">低头分类</div><div class="v">${esc(label(ev, 'head_down_class'))}：${esc(label(ev, 'head_down_reason', label(ev, 'head_down_context')))}</div></div>
        <div class="kv"><div class="k">眼嘴过程</div><div class="v">眼动：${esc(metrics.eyeDynamics)}；哈欠：${esc(metrics.yawnLifecycle)}</div></div>
        <div class="kv"><div class="k">外部行为</div><div class="v">${esc(label(ev, 'external_behavior_summary', '未接入'))}｜来源 ${esc(label(ev, 'external_behavior_source', '-'))}</div></div>
        <div class="kv"><div class="k">驾驶前自检</div><div class="v">${esc(label(ev, 'pre_drive_risk_level', '未填写'))}，${esc(label(ev, 'pre_drive_summary', '-'))}</div></div>
        <div class="kv"><div class="k">处置建议</div><div class="v">${esc(label(ev, 'handling_suggestion', advice(ev)))}</div></div>
        <div class="kv"><div class="k">证据包</div><div class="v">${esc(label(ev, 'evidence_package_path', '-'))}</div></div>
        <div class="kv"><div class="k">状态解释</div><div class="v">${esc(ev.dual_risk_state)}；遮挡 ${esc(ev.occlusion_state)}</div></div>
        ${contributionHtml(ev)}`;
    }

    function alertCard(ev) {
      const key = riskKey(ev);
      if (ev?.type === 'driver_switch' || ev?.driver_switch) {
        return `
          <article class="alert-card" style="--card-risk:#46d5ff">
            <div class="topline">
              <span class="badge">驾驶员切换</span>
              <span class="time">#${esc(ev.id)} ${esc(ev.received_at)}</span>
            </div>
            <div class="alert-grid">
              <div class="k">上一位驾驶员</div><div class="v">${esc(text(ev.old_driver))} / ID=${esc(text(ev.old_driver_id))}</div>
              <div class="k">上一会话</div><div class="v">${esc(text(ev.old_driver_session_id))}｜${esc(text(ev.old_drive_start_time))} 至 ${esc(text(ev.old_drive_end_time))}｜${esc(text(ev.old_drive_duration_text))}</div>
              <div class="k">当前驾驶员</div><div class="v">${esc(text(ev.new_driver || ev.driver))} / ID=${esc(text(ev.new_driver_id || ev.driver_id))}</div>
              <div class="k">新会话</div><div class="v">${esc(text(ev.new_driver_session_id || ev.driver_session_id))}｜开始 ${esc(text(ev.new_drive_start_time || ev.current_drive_start_time))}</div>
              <div class="k">触发依据</div><div class="v">${esc(label(ev, 'driver_switch_reason', '稳定人脸档案与当前驾驶员不一致'))}</div>
            </div>
            <div class="advice">${esc(label(ev, 'handling_suggestion', '已自动结算上一位驾驶员记录，并为新驾驶员开始独立会话。'))}</div>
          </article>`;
      }
      if (ev?.type === 'rest_intervention') {
        return `
          <article class="alert-card" style="--card-risk:#ff8a5c">
            <div class="topline">
              <span class="badge">休息不足干预</span>
              <span class="time">#${esc(ev.id)} ${esc(ev.received_at)}</span>
            </div>
            <div class="alert-grid">
              <div class="k">驾驶员</div><div class="v">${esc(driverLabel(ev))}</div>
              <div class="k">休息情况</div><div class="v">已休息 ${esc(text(ev.rest_duration_text))} / 建议 ${esc(text(ev.rest_recommend_minutes))} 分钟</div>
              <div class="k">处理建议</div><div class="v">${esc(label(ev, 'rest_recommendation'))}</div>
              <div class="k">触发依据</div><div class="v">${esc(label(ev, 'rest_recommend_reason'))}</div>
            </div>
            <div class="advice">该事件会进入历史记录，用于说明“固定停车不等于有效休息”，需要达到建议时长并完成回座复测。</div>
          </article>`;
      }
      return `
        <article class="alert-card" style="--card-risk:${riskColor(key)}">
          <div class="topline">
            <span class="badge">${esc(ev.alert_stage)}</span>
            <span class="time">#${esc(ev.id)} ${esc(ev.received_at)}</span>
          </div>
          <div class="alert-grid">
            <div class="k">驾驶员</div><div class="v">${esc(ev.driver)} / ID=${esc(ev.driver_id)}</div>
            <div class="k">疲劳等级</div><div class="v" style="color:${riskColor(key)}">${esc(ev.fatigue_level)}，风险 ${esc(ev.fatigue_score)}</div>
            <div class="k">注意力风险</div><div class="v">${esc(ev.attention_level)} / ${esc(ev.attention_risk_score)}</div>
            <div class="k">本次时长</div><div class="v">${esc(ev.current_drive_duration_text)}</div>
            <div class="k">行为扩展</div><div class="v">${esc(label(ev, 'head_down_class'))}｜${esc(label(ev, 'external_behavior_summary', '未接入'))}</div>
            <div class="k">触发依据</div><div class="v">${esc(label(ev, 'evidence_reason', ev.dual_risk_state || ev.occlusion_state))}</div>
            <div class="k">证据包</div><div class="v">${esc(label(ev, 'evidence_package_path', '-'))}</div>
          </div>
          <div class="advice">${esc(label(ev, 'handling_suggestion', advice(ev)))}</div>
          <div class="flow">
            <div class="flow-step">1. 接收端侧状态</div>
            <div class="flow-step">2. 记录风险证据</div>
            <div class="flow-step">3. 触发提醒/留痕</div>
          </div>
        </article>`;
    }

    function isRestActive(ev) {
      const machine = text(label(ev, 'rest_state_machine', restState.enabled ? 'RESTING' : 'DRIVING'));
      return restState.enabled || ev?.rest_mode_active === true || ev?.rest_mode_active === 'true' || /REST|PARKED|INVALID/.test(machine);
    }

    function secondsFromDuration(raw) {
      const parts = text(raw).split(':').map(Number).filter((n) => Number.isFinite(n));
      if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
      if (parts.length === 2) return parts[0] * 60 + parts[1];
      return Number(raw) || 0;
    }

    function restSeconds(ev) {
      return Number(label(ev, 'rest_duration_seconds', restState.duration_seconds || 0)) || secondsFromDuration(label(ev, 'rest_duration_text', restState.duration_text || '00:00'));
    }

    function restTargetSeconds(ev) {
      const fromEvent = Number(label(ev, 'rest_recommend_seconds', 0)) || 0;
      if (fromEvent > 0) return fromEvent;
      const level = text(label(ev, 'rest_recommend_level', label(ev, 'pre_rest_fatigue_level', '')));
      if (/重度|SEVERE/.test(level)) return 20 * 60;
      if (/中度|MODERATE/.test(level)) return 15 * 60;
      if (/轻度|MILD/.test(level)) return 8 * 60;
      return 5 * 60;
    }

    function restSeverity(ev) {
      const level = text(label(ev, 'pre_rest_fatigue_level', label(ev, 'rest_recommend_level', '')));
      const visual = Math.max(metric(ev, 'pre_rest_visual_score'), metric(ev, 'visual_fatigue_score'));
      const attention = Math.max(metric(ev, 'pre_rest_attention_score'), metric(ev, 'attention_risk_score'));
      const integrator = Math.max(metric(ev, 'pre_rest_risk_integrator'), metric(ev, 'risk_integrator'));
      if (/重度|SEVERE/.test(level) || visual >= .78 || integrator >= .78) return 'severe';
      if (/中度|MODERATE/.test(level) || visual >= .52 || attention >= .55 || integrator >= .55) return 'moderate';
      if (/轻度|MILD/.test(level) || visual >= .25 || attention >= .25 || integrator >= .25) return 'mild';
      return 'normal';
    }

    function restLevelName(key) {
      return { normal: '短时调整建议', mild: '轻度恢复建议', moderate: '中度恢复建议', severe: '重度恢复建议' }[key] || '恢复建议';
    }

    function restPlan(ev) {
      const severity = restSeverity(ev);
      const recommended = text(label(ev, 'rest_recommendation', ''));
      const plans = {
        normal: ['远眺补水', '活动颈肩和腰背', '确认清醒后再继续驾驶'],
        mild: ['5-10分钟安静休息', '可低音量播放舒缓音乐', '避免一直刷短视频'],
        moderate: ['15分钟以上离开驾驶姿态', '闭眼放松或下车慢走', '恢复前重新观察眼部和注意力'],
        severe: ['20分钟以上停车恢复', '优先闭眼小睡或换人驾驶', '不要用音乐替代真正休息'],
      };
      const reason = text(label(ev, 'rest_recommend_reason', '依据停车前疲劳等级、PERCLOS、闭眼、哈欠、点头和注意力风险综合给出。'));
      return { severity, title: restLevelName(severity), steps: plans[severity], recommendation: recommended && recommended !== '-' ? recommended : plans[severity].join('；'), reason };
    }

    function restQualityModel(ev, elapsed, target) {
      const behavior = text(label(ev, 'rest_behavior', ''));
      const monitor = metric(ev, 'monitor_confidence', null, 0.75);
      const mode = restState.mode || 'quiet';
      const ratio = target > 0 ? Math.max(0, Math.min(1, elapsed / target)) : 0;
      const hasNoFace = /无人脸|离开|NO_FACE|鏃犱汉/.test(behavior + text(label(ev, 'fatigue_level')));
      const isClosedRelax = /闭眼|放松|静坐|闂溂|鏀炬澗|闈欏潗/.test(behavior);
      const isPhone = /手机|低头|用手机|浣庡ご|鎵嬫満/.test(behavior + text(label(ev, 'head_down_context')));
      const isLimited = /受限|遮挡|UNKNOWN|鍙楅檺|閬尅/.test(behavior + text(label(ev, 'occlusion_state'))) || monitor < .42;

      let score = ratio * 0.62 + Math.min(0.28, elapsed / 300 * 0.28);
      if (mode === 'quiet' && isClosedRelax) score += 0.18;
      if (mode === 'walk' && hasNoFace) score += 0.16;
      if (mode === 'breathing') score += 0.08;
      if ((mode === 'music' || mode === 'opera') && ratio < .65) score += 0.04;
      if (isPhone) score -= 0.18;
      if (isLimited) score -= 0.16;

      score = Math.max(0, Math.min(1, score));
      let labelText = '一般';
      let color = '#ffd23f';
      if (isLimited) {
        labelText = '受限';
        color = '#7aa7c7';
      } else if (score >= .72) {
        labelText = '良好';
        color = '#31d17d';
      } else if (score < .34) {
        labelText = '较差';
        color = '#ff8a5c';
      }

      const remaining = Math.max(0, target - elapsed);
      let evidence = '正在累计停车休息时长，并结合检测端行为作为恢复依据。';
      if (mode === 'quiet') evidence = isClosedRelax ? '检测到闭眼/静坐恢复，符合安静休息模式。' : '建议减少看屏幕，保持闭眼放松或安静静坐。';
      if (mode === 'walk') evidence = hasNoFace ? '摄像头未检测到驾驶员，按所选模式记录为疑似离座活动。' : '仍检测到驾驶员在座，建议下车活动颈肩并补水。';
      if (mode === 'breathing') evidence = '按节奏进行呼吸放松，页面节奏点用于演示 4-4-6 放松训练。';
      if (mode === 'music') evidence = '音乐只作为轻度唤醒辅助，主要恢复仍以停车时长和状态复测为准。';
      if (mode === 'opera') evidence = '戏曲/广播用于熟悉声音刺激，适合短暂停车调整，不替代中重度休息。';
      if (isPhone) evidence += ' 当前存在低头/用手机倾向，恢复质量保守评估。';
      if (isLimited) evidence = '画面或关键证据受限，系统不强行确认恢复效果。';

      return { score, labelText, color, remaining, ratio, evidence, behavior, monitor, hasNoFace, isClosedRelax, isPhone, isLimited };
    }

    function formatRemain(seconds) {
      seconds = Math.max(0, Math.round(seconds || 0));
      const m = Math.floor(seconds / 60);
      const s = seconds % 60;
      return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    }

    function liveModeText(mode, quality) {
      if (mode === 'quiet') return quality.isClosedRelax ? '闭眼放松计时中' : '等待闭眼/静坐恢复证据';
      if (mode === 'walk') return quality.hasNoFace ? '疑似离座活动中' : '等待离座或活动证据';
      if (mode === 'breathing') return '呼吸节奏引导中';
      if (mode === 'music') return '辅助唤醒计时中';
      if (mode === 'opera') return '熟悉声音调节中';
      return '恢复模式记录中';
    }

    function breathCueHtml(mode) {
      if (mode !== 'breathing') return '';
      return `<div class="breath-cue"><span class="breath-dot"></span><span>呼吸节奏：吸气 4s / 停顿 4s / 呼气 6s</span></div>`;
    }

    function driverKey(ev) {
      const id = text(ev?.driver_id);
      const name = text(ev?.driver);
      return `${id}|${name}`;
    }

    function driverLabel(ev) {
      const id = text(ev?.driver_id);
      const name = text(ev?.driver);
      return `${name} / ID=${id}`;
    }

    function isDriverSwitchEvent(ev) {
      return ev?.type === 'driver_switch' || ev?.driver_switch === true || ev?.driver_switch === 'true';
    }

    function driverSwitchOldKey(ev) {
      return `${text(ev?.old_driver_id)}|${text(ev?.old_driver)}`;
    }

    function historyAnchorForSession(session) {
      return `history-session-${safeToken(session.focusSwitchEventId || session.driverSessionId || session.key)}`;
    }

    function historyFocusMatches(session) {
      if (!pendingHistoryFocus) return false;
      if (pendingHistoryFocus.eventId && text(session.focusSwitchEventId) === text(pendingHistoryFocus.eventId)) return true;
      if (pendingHistoryFocus.oldSessionId !== '-' && text(session.driverSessionId) === text(pendingHistoryFocus.oldSessionId)) return true;
      return false;
    }

    function eventTypeName(ev) {
      if (ev?.type === 'driver_switch' || ev?.driver_switch) return '驾驶员切换';
      if (ev?.type === 'rest_intervention') return '休息干预';
      if (ev?.type === 'alert' || ev?.source_path === '/api/alert') return '预警';
      if (/REST|PARKED|INVALID/.test(text(ev?.rest_state_machine))) return '休息记录';
      return '状态记录';
    }

    function eventSummary(ev) {
      if (ev?.type === 'driver_switch' || ev?.driver_switch) {
        return `上一位 ${text(ev?.old_driver)} / ID=${text(ev?.old_driver_id)} 已结束 ${text(ev?.old_drive_duration_text)}；当前 ${text(ev?.new_driver || ev?.driver)} / ID=${text(ev?.new_driver_id || ev?.driver_id)} 已开始新会话。`;
      }
      if (ev?.type === 'rest_intervention') {
        return text(label(ev, 'rest_recommendation', '休息不足，建议继续停车恢复或换人驾驶。'));
      }
      const pieces = [
        `疲劳=${text(ev?.fatigue_level)}`,
        `风险=${text(ev?.fatigue_score)}`,
        `注意力=${text(ev?.attention_risk_score)}`,
        `驾驶时长=${text(ev?.current_drive_duration_text)}`,
      ];
      if (ev?.rest_state_machine && ev.rest_state_machine !== '-') pieces.push(`休息=${text(ev.rest_state_machine)} ${text(ev.rest_duration_text)}`);
      return pieces.join('，');
    }

    function parseDurationSeconds(raw) {
      const parts = text(raw).split(':').map(Number).filter((n) => Number.isFinite(n));
      if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
      if (parts.length === 2) return parts[0] * 60 + parts[1];
      return 0;
    }

    function formatSessionDuration(seconds) {
      seconds = Math.max(0, Math.round(seconds || 0));
      const h = Math.floor(seconds / 3600);
      const m = Math.floor((seconds % 3600) / 60);
      const s = seconds % 60;
      return h > 0 ? `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    }

    function fatigueRank(level) {
      const s = text(level);
      if (/重度|SEVERE/.test(s)) return 3;
      if (/中度|MODERATE/.test(s)) return 2;
      if (/轻度|MILD/.test(s)) return 1;
      return 0;
    }

    function eventSeconds(ev) {
      const raw = text(ev?.received_at).slice(0, 19).replace(' ', 'T');
      const ms = Date.parse(raw);
      return Number.isFinite(ms) ? Math.floor(ms / 1000) : 0;
    }

    function driveStartKey(ev) {
      const raw = text(ev?.current_drive_start_time).slice(0, 19);
      return raw && raw !== '-' ? raw : '';
    }

    function historyRestMachine(ev) {
      return text(label(ev, 'rest_state_machine', ''));
    }

    function isHistoryRestEvidence(ev) {
      const machine = historyRestMachine(ev);
      return ev?.type === 'rest_intervention' || /REST|PARKED|INVALID|VALID/.test(machine);
    }

    function isHistoryRestClosed(ev) {
      const machine = historyRestMachine(ev);
      return ev?.type === 'rest_intervention' || /VALID_REST|INVALID_REST/.test(machine);
    }

    function shouldSplitHistorySession(session, ev, seconds, currentDriveStart) {
      if (!session) return true;
      if (isDriverSwitchEvent(ev)) return true;
      const gap = seconds && session.lastEventSeconds ? seconds - session.lastEventSeconds : 0;
      if (gap > 75) return true;
      if (session.forceNextSession && !/RESTING|PARKED_CANDIDATE/.test(historyRestMachine(ev))) return true;
      if (currentDriveStart && session.driveStartKey && currentDriveStart !== session.driveStartKey) return true;
      return false;
    }

    function createHistorySession(ev, key, seconds, currentDriveStart, index) {
      return {
        key: `${key}|${currentDriveStart || text(ev.received_at).slice(0, 19)}|${index}`,
        driver: ev.driver,
        driver_id: ev.driver_id,
        driverLabel: driverLabel(ev),
        driverSessionId: text(ev.driver_session_id || ev.new_driver_session_id || ev.old_driver_session_id || '-'),
        driverStatus: text(ev.driver_status || '-'),
        previousEnd: text(ev.previous_drive_end_time || ev.new_previous_drive_end_time || ev.old_drive_end_time || '-'),
        switchDetail: null,
        focusSwitchEventId: null,
        start: ev.received_at,
        end: ev.received_at,
        driveStartKey: currentDriveStart,
        firstEventSeconds: seconds,
        lastEventSeconds: seconds,
        driveSeconds: 0,
        maxFatigueLevel: ev.fatigue_level || '-',
        maxFatigueScore: Number(ev.fatigue_score || 0),
        maxAttention: Number(ev.attention_risk_score || 0),
        alertCount: 0,
        restCount: 0,
        restSeconds: 0,
        restQuality: '-',
        validRest: false,
        invalidRest: false,
        interventions: 0,
        driverSwitchCount: 0,
        forceNextSession: false,
        lastRestMachine: historyRestMachine(ev),
        splitIndex: index,
        events: [],
      };
    }

    function appendHistoryEvent(session, ev, seconds) {
      const machine = historyRestMachine(ev);
      session.end = ev.received_at || session.end;
      session.lastEventSeconds = seconds || session.lastEventSeconds;
      if (ev.driver_session_id || ev.new_driver_session_id || ev.old_driver_session_id) {
        session.driverSessionId = text(ev.driver_session_id || ev.new_driver_session_id || ev.old_driver_session_id);
      }
      if (ev.driver_status && ev.driver_status !== '-') session.driverStatus = text(ev.driver_status);
      if (ev.previous_drive_end_time && ev.previous_drive_end_time !== '-') session.previousEnd = text(ev.previous_drive_end_time);
      session.driveSeconds = Math.max(session.driveSeconds, parseDurationSeconds(ev.current_drive_duration_text));
      if (fatigueRank(ev.fatigue_level) > fatigueRank(session.maxFatigueLevel)) session.maxFatigueLevel = ev.fatigue_level;
      session.maxFatigueScore = Math.max(session.maxFatigueScore, Number(ev.fatigue_score || 0));
      session.maxAttention = Math.max(session.maxAttention, Number(ev.attention_risk_score || 0));
      if (ev.type === 'alert' || ev.source_path === '/api/alert') session.alertCount += 1;
      if (isHistoryRestEvidence(ev)) {
        session.restCount += 1;
        session.restSeconds = Math.max(session.restSeconds, Number(ev.rest_duration_seconds || 0));
        if (ev.rest_quality && ev.rest_quality !== '-') session.restQuality = ev.rest_quality;
        if (machine === 'VALID_REST') session.validRest = true;
        if (machine === 'INVALID_REST') session.invalidRest = true;
      }
      if (ev.type === 'rest_intervention') {
        session.interventions += 1;
        session.invalidRest = true;
        session.restQuality = ev.rest_quality || '较差';
      }
      if (isDriverSwitchEvent(ev)) {
        session.driverSwitchCount += 1;
        session.driver = ev.old_driver || session.driver;
        session.driver_id = ev.old_driver_id || session.driver_id;
        session.driverLabel = `${text(ev.old_driver || session.driver)} / ID=${text(ev.old_driver_id || session.driver_id)}`;
        session.driverSessionId = text(ev.old_driver_session_id || session.driverSessionId);
        session.driveStartKey = text(ev.old_drive_start_time || session.driveStartKey || '-');
        if (ev.old_drive_start_time && ev.old_drive_start_time !== '-') session.start = ev.old_drive_start_time;
        if (ev.old_drive_end_time && ev.old_drive_end_time !== '-') session.end = ev.old_drive_end_time;
        session.previousEnd = text(ev.old_drive_end_time || session.previousEnd);
        session.focusSwitchEventId = text(ev.id);
        session.switchDetail = {
          oldDriver: text(ev.old_driver || session.driver),
          oldDriverId: text(ev.old_driver_id || session.driver_id),
          oldSessionId: text(ev.old_driver_session_id || '-'),
          oldStart: text(ev.old_drive_start_time || '-'),
          oldEnd: text(ev.old_drive_end_time || '-'),
          oldDuration: text(ev.old_drive_duration_text || '-'),
          newDriver: text(ev.new_driver || ev.driver || '-'),
          newDriverId: text(ev.new_driver_id || ev.driver_id || '-'),
          newSessionId: text(ev.new_driver_session_id || ev.driver_session_id || '-'),
          newStart: text(ev.new_drive_start_time || ev.current_drive_start_time || '-'),
          note: text(ev.driver_switch_archive_note || '检测到驾驶人员更换，上一位驾驶信息和记录已自动保存，现在开启新驾驶记录'),
        };
        session.driveSeconds = Math.max(session.driveSeconds, parseDurationSeconds(ev.old_drive_duration_text));
        session.forceNextSession = true;
      }
      if (session.events.length > 0 && isHistoryRestClosed(ev) && session.lastRestMachine !== machine) {
        session.forceNextSession = true;
      }
      session.lastRestMachine = machine;
      session.events.push(ev);
    }

    function buildDriveSessions(events) {
      const chronological = [...events].reverse();
      const sessions = [];
      const currentByDriver = new Map();
      let sessionIndex = 0;
      chronological.forEach((ev) => {
        const key = isDriverSwitchEvent(ev) ? driverSwitchOldKey(ev) : driverKey(ev);
        const seconds = eventSeconds(ev);
        const currentDriveStart = isDriverSwitchEvent(ev) ? text(ev.old_drive_start_time || '') : driveStartKey(ev);
        let session = currentByDriver.get(key);
        if (shouldSplitHistorySession(session, ev, seconds, currentDriveStart)) {
          sessionIndex += 1;
          session = createHistorySession(ev, key, seconds, currentDriveStart, sessionIndex);
          sessions.push(session);
          currentByDriver.set(key, session);
        }
        appendHistoryEvent(session, ev, seconds);
      });
      return sessions.reverse();
    }

    function sessionTypeName(session) {
      if (session.driverSwitchCount > 0) return '驾驶员切换';
      if (session.interventions > 0 || session.invalidRest) return '休息不足';
      if (session.validRest) return '有效休息';
      if (session.restCount > 0) return '休息记录';
      if (session.alertCount > 0) return '预警会话';
      return '驾驶会话';
    }

    function sessionSummary(session) {
      const restText = session.restCount > 0
        ? `${formatSessionDuration(session.restSeconds)}，${session.validRest ? '已达标' : session.invalidRest ? '未达标' : '记录中'}`
        : '无停车休息记录';
      return `驾驶 ${formatSessionDuration(session.driveSeconds)}，最高疲劳=${text(session.maxFatigueLevel)}，最高风险=${session.maxFatigueScore.toFixed(2)}，预警=${session.alertCount} 次，休息=${restText}`;
    }

    function renderHistory(events = cachedHistoryEvents) {
      const sessions = buildDriveSessions(events);
      const drivers = new Map();
      sessions.forEach((session) => drivers.set(`${session.driver_id}|${session.driver}`, session.driverLabel));
      historyFilters.innerHTML = [
        `<button class="driver-chip ${selectedHistoryDriver === 'ALL' ? 'active' : ''}" type="button" data-driver-key="ALL">全部驾驶员 · ${sessions.length} 次</button>`,
        ...Array.from(drivers.entries()).slice(0, 12).map(([key, labelText]) =>
          `<button class="driver-chip ${selectedHistoryDriver === key ? 'active' : ''}" type="button" data-driver-key="${esc(key)}">${esc(labelText)}</button>`
        )
      ].join('');
      const filtered = selectedHistoryDriver === 'ALL' ? sessions : sessions.filter((session) => `${session.driver_id}|${session.driver}` === selectedHistoryDriver);
      historyList.innerHTML = filtered.length
        ? filtered.slice(0, 200).map((session) => `
          <article class="history-item">
            <div class="history-meta">开始<br>${esc(session.start)}<br>结束<br>${esc(session.end)}</div>
            <div>
              <b>${esc(session.driverLabel)}</b>
              <div class="history-meta">${esc(sessionSummary(session))}</div>
              <div class="session-grid">
                <div class="session-metric"><b>驾驶时长</b><span>${esc(formatSessionDuration(session.driveSeconds))}</span></div>
                <div class="session-metric"><b>疲劳状态</b><span>${esc(text(session.maxFatigueLevel))} / ${session.maxFatigueScore.toFixed(2)}</span></div>
                <div class="session-metric"><b>休息程度</b><span>${esc(session.restQuality)} ${session.validRest ? '有效' : session.invalidRest ? '不足' : '未确认'}</span></div>
                <div class="session-metric"><b>干预/预警</b><span>${session.interventions} / ${session.alertCount}</span></div>
                <div class="session-metric"><b>会话ID</b><span>${esc(session.driverSessionId || '-')}</span></div>
                <div class="session-metric"><b>认证状态</b><span>${esc(session.driverStatus || '-')}</span></div>
                <div class="session-metric"><b>上次结束</b><span>${esc(session.previousEnd || '-')}</span></div>
              </div>
              ${session.switchDetail ? `<div class="session-detail">驾驶员切换：上一位 ${esc(session.switchDetail.oldDriver)} / ID=${esc(session.switchDetail.oldDriverId)}，会话 ${esc(session.switchDetail.oldSessionId)}，${esc(session.switchDetail.oldStart)} 至 ${esc(session.switchDetail.oldEnd)}，时长 ${esc(session.switchDetail.oldDuration)}；新驾驶员 ${esc(session.switchDetail.newDriver)} / ID=${esc(session.switchDetail.newDriverId)}，新会话 ${esc(session.switchDetail.newSessionId)}，开始 ${esc(session.switchDetail.newStart)}。</div>` : ''}
              <div class="session-detail">本次记录聚合 ${session.events.length} 条实时数据。历史来自本地持久日志 cloud_alert_demo_events.jsonl，清空本次演示不会删除这些会话。</div>
            </div>
            <div class="history-type">${esc(sessionTypeName(session))}</div>
          </article>`).join('')
        : '<div class="empty">暂无该驾驶员的驾驶会话记录。</div>';
    }

    function sessionTypeNameReadable(session) {
      if (session.driverSwitchCount > 0) return '驾驶员更换归档';
      if (session.interventions > 0 || session.invalidRest) return '休息不足';
      if (session.validRest) return '有效休息';
      if (session.restCount > 0) return '休息记录';
      if (session.alertCount > 0) return '预警会话';
      return '驾驶会话';
    }

    function sessionSummaryReadable(session) {
      const restText = session.restCount > 0
        ? `${formatSessionDuration(session.restSeconds)}，${session.validRest ? '已达标' : session.invalidRest ? '未达标' : '记录中'}`
        : '无停车休息记录';
      return `驾驶 ${formatSessionDuration(session.driveSeconds)}，最高疲劳=${text(session.maxFatigueLevel)}，最高风险=${session.maxFatigueScore.toFixed(2)}，预警=${session.alertCount} 次，休息=${restText}`;
    }

    function renderHistory(events = cachedHistoryEvents) {
      const sessions = buildDriveSessions(events);
      const drivers = new Map();
      sessions.forEach((session) => drivers.set(`${session.driver_id}|${session.driver}`, session.driverLabel));
      historyFilters.innerHTML = [
        `<button class="driver-chip ${selectedHistoryDriver === 'ALL' ? 'active' : ''}" type="button" data-driver-key="ALL">全部驾驶员 · ${sessions.length} 次</button>`,
        ...Array.from(drivers.entries()).slice(0, 12).map(([key, labelText]) =>
          `<button class="driver-chip ${selectedHistoryDriver === key ? 'active' : ''}" type="button" data-driver-key="${esc(key)}">${esc(labelText)}</button>`
        )
      ].join('');

      const filtered = selectedHistoryDriver === 'ALL'
        ? sessions
        : sessions.filter((session) => `${session.driver_id}|${session.driver}` === selectedHistoryDriver);

      historyList.innerHTML = filtered.length
        ? filtered.slice(0, 300).map((session) => {
          const focused = historyFocusMatches(session);
          const anchorId = historyAnchorForSession(session);
          const switchDetail = session.switchDetail
            ? `<div class="session-detail">${esc(session.switchDetail.note)}<br>上一位：${esc(session.switchDetail.oldDriver)} / ID=${esc(session.switchDetail.oldDriverId)}，会话 ${esc(session.switchDetail.oldSessionId)}，${esc(session.switchDetail.oldStart)} 至 ${esc(session.switchDetail.oldEnd)}，时长 ${esc(session.switchDetail.oldDuration)}；新驾驶员：${esc(session.switchDetail.newDriver)} / ID=${esc(session.switchDetail.newDriverId)}，新会话 ${esc(session.switchDetail.newSessionId)}，开始 ${esc(session.switchDetail.newStart)}。</div>`
            : '';
          return `
          <article class="history-item ${focused ? 'history-focus' : ''}" id="${esc(anchorId)}" data-session-id="${esc(session.driverSessionId || '-')}" data-switch-event-id="${esc(session.focusSwitchEventId || '-')}">
            <div class="history-meta">开始<br>${esc(session.start)}<br>结束<br>${esc(session.end)}</div>
            <div>
              <b>${esc(session.driverLabel)}</b>
              ${focused ? '<div class="session-focus-note">已定位到刚刚换人时自动归档的上一位驾驶员记录。</div>' : ''}
              <div class="history-meta">${esc(sessionSummaryReadable(session))}</div>
              <div class="session-grid">
                <div class="session-metric"><b>驾驶时长</b><span>${esc(formatSessionDuration(session.driveSeconds))}</span></div>
                <div class="session-metric"><b>疲劳状态</b><span>${esc(text(session.maxFatigueLevel))} / ${session.maxFatigueScore.toFixed(2)}</span></div>
                <div class="session-metric"><b>休息程度</b><span>${esc(session.restQuality)} ${session.validRest ? '有效' : session.invalidRest ? '不足' : '未确认'}</span></div>
                <div class="session-metric"><b>干预/预警</b><span>${session.interventions} / ${session.alertCount}</span></div>
                <div class="session-metric"><b>会话ID</b><span>${esc(session.driverSessionId || '-')}</span></div>
                <div class="session-metric"><b>认证状态</b><span>${esc(session.driverStatus || '-')}</span></div>
                <div class="session-metric"><b>上次结束</b><span>${esc(session.previousEnd || '-')}</span></div>
              </div>
              ${switchDetail}
              <div class="session-detail">本次记录聚合 ${session.events.length} 条实时数据。历史来自本地持久日志 cloud_alert_demo_events.jsonl，清空本次演示不会删除这些会话。</div>
            </div>
            <div class="history-type">${esc(sessionTypeNameReadable(session))}</div>
          </article>`;
        }).join('')
        : '<div class="empty">暂无该驾驶员的驾驶会话记录。</div>';
    }

    function focusPendingHistoryCard() {
      if (!pendingHistoryFocus) return;
      requestAnimationFrame(() => {
        const cards = Array.from(historyList.querySelectorAll('.history-item'));
        const target = cards.find((card) =>
          text(card.dataset.switchEventId) === text(pendingHistoryFocus.eventId)
          || (text(pendingHistoryFocus.oldSessionId) !== '-' && text(card.dataset.sessionId) === text(pendingHistoryFocus.oldSessionId))
        );
        if (!target) return;
        target.classList.add('history-focus');
        target.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    }

    async function openHistoryAndFocusDriverSwitch(ev) {
      if (!ev) return;
      pendingHistoryFocus = {
        eventId: text(ev.id),
        oldSessionId: text(ev.old_driver_session_id || '-'),
      };
      selectedHistoryDriver = 'ALL';
      historyModal.classList.add('show');
      await loadHistory();
      focusPendingHistoryCard();
    }

    function eventReceivedMs(ev) {
      const raw = text(ev?.received_at).slice(0, 19).replace(' ', 'T');
      const ms = Date.parse(raw);
      return Number.isFinite(ms) ? ms : 0;
    }

    function showIntervention(ev) {
      if (!ev) {
        interventionBanner.classList.remove('show');
        interventionBanner.innerHTML = '';
        return;
      }
      interventionBanner.classList.add('show');
      interventionBanner.innerHTML = `休息不足干预：${esc(driverLabel(ev))} 本次停车休息 ${esc(text(ev.rest_duration_text))}，未达到建议 ${esc(text(ev.rest_recommend_minutes))} 分钟。建议继续停车恢复、回座复测或换人驾驶。`;
    }

    async function loadHistory() {
      historyList.innerHTML = '<div class="empty">正在读取本地历史日志...</div>';
      try {
        const res = await fetch('/history?limit=5000', { cache: 'no-store' });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const data = await res.json();
        cachedHistoryEvents = data.events || [];
        renderHistory(cachedHistoryEvents);
      } catch (err) {
        cachedHistoryEvents = cachedEvents;
        renderHistory(cachedHistoryEvents);
        historyList.insertAdjacentHTML('afterbegin', `<div class="empty">读取持久历史失败，已临时显示当前看板记录：${esc(err)}</div>`);
      }
    }

    function openHistory() {
      historyModal.classList.add('show');
      loadHistory();
    }

    function closeHistory() {
      historyModal.classList.remove('show');
    }

    function modeList(planSeverity) {
      const list = [
        ['quiet', '安静闭眼', '优先恢复', '适合中重度疲劳'],
        ['music', '舒缓音乐', '轻度唤醒', '低音量稳定节奏'],
        ['opera', '戏曲/广播', '熟悉声音', '短暂停车调整'],
        ['breathing', '呼吸放松', '降低紧张', '按节奏深呼吸'],
        ['walk', '下车活动', '体动恢复', '活动颈肩远眺'],
      ];
      if (planSeverity === 'severe') return list.map((item) => item[0] === 'quiet' ? [item[0], item[1], '推荐', '重度优先真正休息'] : item);
      if (planSeverity === 'moderate') return list.map((item) => item[0] === 'walk' ? [item[0], item[1], '推荐', '先离开驾驶姿态'] : item);
      return list;
    }

    function snapshotValue(ev, key, fallbackKey = null) {
      const v = metric(ev, key, fallbackKey);
      return Number.isFinite(v) ? v.toFixed(2) : '-';
    }

    function liveRiskIntegrator(ev) {
      return Math.max(
        metric(ev, 'risk_integrator'),
        metric(ev, 'raw_fatigue_score'),
        metric(ev, 'evidence_combined_score'),
        metric(ev, 'visual_fatigue_score')
      );
    }

    function riskIntegratorLabel(ev) {
      const current = liveRiskIntegrator(ev);
      const preRest = metric(ev, 'pre_rest_risk_integrator');
      if (preRest > 0) return `当前 ${current.toFixed(2)} / 停车前 ${preRest.toFixed(2)}`;
      return `当前 ${current.toFixed(2)}`;
    }

    function restTimelineHtml(machine) {
      const nodes = [
        ['DRIVING', '驾驶'],
        ['PARKED_CANDIDATE', '刚停车'],
        ['RESTING', '休息中'],
        ['VALID_REST', '有效休息'],
        ['INVALID_REST', '休息不足'],
      ];
      return `<div class="rest-timeline">${nodes.map(([code, labelText]) => `
        <div class="timeline-node ${machine === code ? 'active' : ''}">${esc(labelText)}<br>${esc(code)}</div>`).join('')}</div>`;
    }

    function recoveryPanel(ev) {
      const machine = text(label(ev, 'rest_state_machine', restState.enabled ? 'RESTING' : 'DRIVING'));
      const plan = restPlan(ev || {});
      const key = plan.severity;
      const elapsed = restSeconds(ev || {});
      const target = restTargetSeconds(ev || {});
      const pct = Math.max(2, Math.min(100, target > 0 ? Math.round(elapsed / target * 100) : 0));
      const currentMode = restState.mode || 'quiet';
      const modeDetail = restState.mode_detail || '停车休息干预模式已记录。';
      const progressText = text(label(ev, 'rest_progress_text', `${restState.duration_text || '00:00'}/${Math.round(target / 60)}分钟`));
      const quality = restQualityModel(ev || {}, elapsed, target);
      const modeLive = liveModeText(currentMode, quality);
      const meterPct = Math.round(quality.score * 100);
      return `
        <div class="recovery-panel" style="--rest-pct:${pct}%;--quality-color:${quality.color}">
          <div class="recovery-hero">
            <div class="recovery-ring"><span>${pct}%</span></div>
            <div>
              <div class="recovery-title">${esc(plan.title)}</div>
              <div class="recovery-sub">
                ${esc(plan.recommendation)}<br>
                当前进度：${esc(progressText)}，恢复质量：<span class="quality-pill" style="--quality-color:${quality.color}">${esc(quality.labelText)}</span>
              </div>
            </div>
          </div>
          <div class="recovery-plan">
            ${plan.steps.map((step, idx) => `<div class="plan-step"><b>${idx + 1}. ${esc(step)}</b><span>停车休息阶段记录为恢复行为，不触发疲劳驾驶预警。</span></div>`).join('')}
          </div>
          <div class="mode-grid">
            ${modeList(key).map(([mode, name, tag, detail]) => `
              <button class="mode-btn ${currentMode === mode ? 'active' : ''}" type="button" data-rest-mode="${esc(mode)}">
                <strong>${esc(name)}</strong>
                <small>${esc(tag)}｜${esc(detail)}</small>
              </button>`).join('')}
          </div>
          <div class="mode-live-card" style="--quality-color:${quality.color}">
            <div class="row">
              <b>当前模式：${esc(restState.mode_name || '安静闭眼')}｜${esc(modeLive)}</b>
              <span class="quality-pill" style="--quality-color:${quality.color}">${esc(quality.labelText)}</span>
            </div>
            <p>${esc(quality.evidence)} ${esc(modeDetail)} 当前只做本机云端模拟，后续可接本地音频、手机端或车机播放接口。</p>
            ${breathCueHtml(currentMode)}
            <div class="recovery-meter" style="--quality-color:${quality.color}"><span style="--meter-width:${meterPct}%"></span></div>
          </div>
          <div class="snapshot-grid">
            <div class="snapshot-card"><b>停车前等级</b><span>${esc(label(ev, 'pre_rest_fatigue_level', label(ev, 'fatigue_level', '-')))}</span></div>
            <div class="snapshot-card"><b>视觉/注意力</b><span>${snapshotValue(ev, 'pre_rest_visual_score', 'visual_fatigue_score')} / ${snapshotValue(ev, 'pre_rest_attention_score', 'attention_risk_score')}</span></div>
            <div class="snapshot-card"><b>PERCLOS</b><span>${snapshotValue(ev, 'pre_rest_perclos20', 'perclos20')} / ${snapshotValue(ev, 'pre_rest_perclos60', 'perclos60')}</span></div>
            <div class="snapshot-card"><b>风险积分</b><span>${esc(riskIntegratorLabel(ev))}</span></div>
          </div>
          <div class="snapshot-grid">
            <div class="quality-card"><b>检测行为</b><span>${esc(quality.behavior || label(ev, 'rest_behavior', '-'))}</span></div>
            <div class="quality-card"><b>质量判断</b><span>${esc(quality.labelText)}，还差 ${esc(formatRemain(quality.remaining))} 达到建议休息</span></div>
            <div class="quality-card"><b>闭眼/哈欠</b><span>${snapshotValue(ev, 'pre_rest_eye_close_seconds', 'continuous_eye_close_seconds')}s / ${snapshotValue(ev, 'pre_rest_yawn_rate', 'yawn_rate')}/min</span></div>
            <div class="quality-card"><b>回座复测</b><span>${pct >= 100 ? '建议回到镜头前复测 5-10 秒。' : '达到建议时长后再复测眼部、头姿和注意力。'}</span></div>
          </div>
          ${restTimelineHtml(machine)}
          <div class="research-note">
            依据：短时停车休息、小睡、低强度体动和放松训练可作为驾驶疲劳干预；音乐/戏曲只作为轻度唤醒和情绪调节，不能替代中重度疲劳下的真正休息或换人驾驶。${esc(plan.reason)}
          </div>
        </div>`;
    }

    async function refresh() {
      try {
        const res = await fetch('/events?limit=80', { cache: 'no-store' });
        const data = await res.json();
        await refreshRestState(false);
        const events = data.events || [];
        cachedEvents = events;
        const latestDriverSwitch = events.find(isDriverSwitchEvent);
        if (latestDriverSwitch) {
          const switchId = text(latestDriverSwitch.id);
          const switchMs = eventReceivedMs(latestDriverSwitch);
          if (!driverSwitchWatcherPrimed) {
            latestDriverSwitchId = switchId;
            driverSwitchWatcherPrimed = true;
            if (switchMs >= dashboardLoadedAtMs - 3000) await openHistoryAndFocusDriverSwitch(latestDriverSwitch);
          } else if (switchId !== latestDriverSwitchId) {
            latestDriverSwitchId = switchId;
            await openHistoryAndFocusDriverSwitch(latestDriverSwitch);
          }
        } else {
          driverSwitchWatcherPrimed = true;
        }
        const telemetryEvents = events.filter(ev => ev.type === 'telemetry' || ev.source_path === '/api/telemetry');
        const latestLive = telemetryEvents[0] || events[0];
        const alerts = events.filter(ev => ev.type === 'alert' || ev.source_path === '/api/alert' || ev.type === 'rest_intervention' || ev.type === 'driver_switch');
        const latestIntervention = events.find(ev => ev.type === 'rest_intervention');
        let key = latestLive ? riskKey(latestLive) : 'limited';
        const restActive = isRestActive(latestLive);
        if (restActive && latestLive) key = restSeverity(latestLive);

        document.getElementById('total').textContent = data.stats.total;
        document.getElementById('alerts').textContent = data.stats.alerts;
        document.getElementById('telemetry').textContent = data.stats.telemetry;
        document.getElementById('status').textContent = '正常';
        document.getElementById('updated').textContent = '最后刷新：' + new Date().toLocaleTimeString();
        document.body.dataset.risk = key;
        riskStrip.style.setProperty('--risk-width', `${Math.max(3, Math.min(100, Number(latestLive?.fatigue_score || 0) * 100))}%`);
        liveTag.textContent = latestLive ? riskName(key) : '等待数据';
        rightPanelTitle.textContent = restActive ? '停车恢复建议' : '云端预警事件';
        alertTag.textContent = restActive ? '恢复干预' : `${alerts.length} 条预警`;
        liveContent.className = latestLive ? '' : 'empty';
        liveContent.innerHTML = latestLive ? liveCard(latestLive) : '还没有收到实时状态。先运行检测程序。';
        if (restActive) {
          alertList.innerHTML = recoveryPanel(latestLive || {});
        } else {
          alertList.innerHTML = alerts.length
            ? alerts.slice(0, 3).map(alertCard).join('')
            : '<div class="empty">暂无二级/三级预警。出现中高风险时这里会独立记录。</div>';
        }
        if (latestIntervention && latestIntervention.id !== latestInterventionId) {
          latestInterventionId = latestIntervention.id;
          showIntervention(latestIntervention);
        }
      } catch (err) {
        document.getElementById('status').textContent = '断开';
        document.getElementById('updated').textContent = '刷新失败：' + err;
      }
    }
    async function refreshRestState(updateText = true) {
      try {
        const res = await fetch('/api/rest/state', { cache: 'no-store' });
        const data = await res.json();
        restState = data.rest || { enabled: false, duration_text: '00:00' };
        restToggleBtn.classList.toggle('active', !!restState.enabled);
        restToggleBtn.textContent = restState.enabled ? `停车休息中 ${restState.duration_text || '00:00'}` : '模拟停车休息';
        if (updateText) document.getElementById('updated').textContent = '休息状态已刷新：' + new Date().toLocaleTimeString();
      } catch (err) {
        restToggleBtn.textContent = '休息状态未知';
      }
    }
    async function toggleRest() {
      restToggleBtn.disabled = true;
      try {
        const res = await fetch('/api/rest/toggle', {
          method: 'POST',
          cache: 'no-store',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ enabled: !restState.enabled })
        });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const data = await res.json();
        restState = data.rest || restState;
        if (data.intervention) {
          latestInterventionId = data.intervention.id;
          showIntervention(data.intervention);
          selectedHistoryDriver = driverKey(data.intervention);
        }
        await refreshRestState(false);
        await refresh();
        if (data.intervention) openHistory();
      } catch (err) {
        document.getElementById('updated').textContent = '休息切换失败：' + err;
      } finally {
        restToggleBtn.disabled = false;
      }
    }
    async function setRestMode(mode) {
      try {
        const res = await fetch('/api/rest/mode', {
          method: 'POST',
          cache: 'no-store',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ mode })
        });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const data = await res.json();
        restState = data.rest || restState;
        await refresh();
      } catch (err) {
        document.getElementById('updated').textContent = '休息模式切换失败：' + err;
      }
    }
    async function clearDemo() {
      if (!confirm('只清空当前看板临时数据，不删除本地历史驾驶记录和驾驶员档案。确定清空？')) return;
      clearDemoBtn.disabled = true;
      clearDemoBtn.textContent = '清空中...';
      try {
        const res = await fetch('/api/clear', { method: 'POST', cache: 'no-store' });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        document.body.dataset.risk = 'limited';
        riskStrip.style.setProperty('--risk-width', '3%');
        await refresh();
      } catch (err) {
        document.getElementById('updated').textContent = '清空失败：' + err;
      } finally {
        clearDemoBtn.disabled = false;
        clearDemoBtn.textContent = '清空本次演示';
      }
    }
    clearDemoBtn.addEventListener('click', clearDemo);
    historyBtn.addEventListener('click', openHistory);
    historyCloseBtn.addEventListener('click', closeHistory);
    historyModal.addEventListener('click', (event) => {
      if (event.target === historyModal) closeHistory();
    });
    historyFilters.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-driver-key]');
      if (!btn) return;
      selectedHistoryDriver = btn.dataset.driverKey;
      renderHistory(cachedHistoryEvents);
    });
    restToggleBtn.addEventListener('click', toggleRest);
    alertList.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-rest-mode]');
      if (btn) setRestMode(btn.dataset.restMode);
    });
    refreshRestState(false);
    refresh();
    setInterval(refresh, 1000);
  </script>
</body>
</html>
"""


class DemoHandler(BaseHTTPRequestHandler):
    store: EventStore

    def log_message(self, fmt: str, *args) -> None:
        print(f"[{now_text()}] {self.address_string()} {fmt % args}")

    def send_common_headers(self, content_type: str) -> None:
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")

    def respond_json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_common_headers("application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def respond_html(self, html: str) -> None:
        data = html.encode("utf-8")
        self.send_response(200)
        self.send_common_headers("text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_common_headers("text/plain; charset=utf-8")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.respond_html(dashboard_html())
            return
        if parsed.path == "/health":
            self.respond_json(200, {"ok": True, "time": now_text(), "stats": self.store.stats()})
            return
        if parsed.path == "/api/rest/state":
            self.respond_json(200, {"ok": True, "time": now_text(), "rest": get_rest_state()})
            return
        if parsed.path == "/events":
            query = parse_qs(parsed.query)
            limit = int(query.get("limit", ["80"])[0])
            limit = max(1, min(limit, 300))
            self.respond_json(200, {"events": self.store.list_recent(limit), "stats": self.store.stats()})
            return
        if parsed.path == "/history":
            query = parse_qs(parsed.query)
            limit = int(query.get("limit", ["5000"])[0])
            self.respond_json(200, {"events": self.store.list_history(limit), "stats": self.store.stats(), "log_path": str(self.store.log_path)})
            return
        self.respond_json(404, {"ok": False, "error": "not_found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/clear":
            self.store.clear()
            self.respond_json(200, {"ok": True, "cleared": True, "time": now_text(), "stats": self.store.stats()})
            return
        if parsed.path == "/api/rest/toggle":
            length = int(self.headers.get("Content-Length", "0") or "0")
            payload = {}
            if length > 0:
                raw = self.rfile.read(min(length, 100_000))
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    payload = {}
            current = bool(get_rest_state()["enabled"])
            enabled = bool(payload.get("enabled")) if isinstance(payload, dict) and "enabled" in payload else (not current)
            rest_before_stop = get_rest_state()
            interruption = None
            if current and not enabled:
                latest = self.store.stats().get("latest")
                interruption = build_rest_interruption_event(rest_before_stop, latest)
                if interruption:
                    interruption = self.store.add_system_event(interruption)
                    REST_STATE["last_interruption"] = interruption
            self.respond_json(200, {"ok": True, "rest": set_rest_enabled(enabled), "intervention": interruption, "time": now_text()})
            return
        if parsed.path == "/api/rest/mode":
            length = int(self.headers.get("Content-Length", "0") or "0")
            payload = {}
            if length > 0:
                raw = self.rfile.read(min(length, 100_000))
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    payload = {}
            mode = str(payload.get("mode") or "quiet") if isinstance(payload, dict) else "quiet"
            self.respond_json(200, {"ok": True, "rest": set_rest_mode(mode), "time": now_text()})
            return
        if parsed.path not in {"/api/telemetry", "/api/alert"}:
            self.respond_json(404, {"ok": False, "error": "not_found"})
            return

        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 2_000_000:
            self.respond_json(400, {"ok": False, "error": "invalid_content_length"})
            return

        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.respond_json(400, {"ok": False, "error": f"invalid_json: {exc}"})
            return
        if not isinstance(payload, dict):
            self.respond_json(400, {"ok": False, "error": "payload_must_be_object"})
            return

        event_type = "alert" if parsed.path == "/api/alert" else "telemetry"
        event = self.store.add(payload, event_type, parsed.path)
        self.respond_json(200, {"ok": True, "event": event})


def main() -> None:
    args = parse_args()
    log_path = Path(args.log)
    if not log_path.is_absolute():
        log_path = Path(__file__).resolve().parent / log_path

    DemoHandler.store = EventStore(log_path, max_events=max(20, args.max_events))
    server = ThreadingHTTPServer((args.host, args.port), DemoHandler)
    print(f"Cloud alert demo dashboard: http://{args.host}:{args.port}")
    print(f"Event log: {log_path}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
