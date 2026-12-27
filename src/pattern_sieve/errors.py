from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ErrorSpec:
    code: str
    http_status: int
    exit_code: int
    message: str


ERRORS: dict[str, ErrorSpec] = {
    "bad_request": ErrorSpec("bad_request", 400, 2, "请求参数错误"),
    "validation_error": ErrorSpec("validation_error", 400, 2, "参数校验失败"),
    "invalid_query": ErrorSpec("invalid_query", 400, 2, "查询参数非法"),
    "invalid_json": ErrorSpec("invalid_json", 400, 2, "请求不是合法 JSON"),
    "invalid_request": ErrorSpec("invalid_request", 400, 2, "请求格式不正确"),
    "invalid_path": ErrorSpec("invalid_path", 400, 2, "路径非法"),
    "invalid_config": ErrorSpec("invalid_config", 400, 2, "配置错误"),
    "invalid_report": ErrorSpec("invalid_report", 400, 2, "报告格式不正确"),
    "missing_report": ErrorSpec("missing_report", 400, 2, "找不到报告"),
    "empty_report": ErrorSpec("empty_report", 400, 2, "报告为空"),
    "invalid_labels": ErrorSpec("invalid_labels", 400, 2, "标签格式不正确"),
    "invalid_manifest": ErrorSpec("invalid_manifest", 400, 2, "manifest 校验失败"),
    "invalid_version_name": ErrorSpec("invalid_version_name", 400, 2, "版本名非法"),
    "invalid_strategy": ErrorSpec("invalid_strategy", 400, 2, "未知采集策略"),
    "invalid_bucket": ErrorSpec("invalid_bucket", 400, 2, "未知目标桶"),
    "invalid_min_support": ErrorSpec("invalid_min_support", 400, 2, "min-support 非法"),
    "invalid_splits": ErrorSpec("invalid_splits", 400, 2, "splits 非法"),
    "invalid_base_source": ErrorSpec("invalid_base_source", 400, 2, "base 来源冲突"),
    "invalid_base_prompt": ErrorSpec("invalid_base_prompt", 400, 2, "base prompt 非法"),
    "empty_base_file": ErrorSpec("empty_base_file", 400, 2, "base-file 为空"),
    "invalid_base_file": ErrorSpec("invalid_base_file", 400, 2, "base-file 无法读取"),
    "no_base_prompt": ErrorSpec("no_base_prompt", 400, 2, "没有可用 base prompt"),
    "invalid_cli": ErrorSpec("invalid_cli", 400, 2, "CLI 参数错误"),
    "unauthorized": ErrorSpec("unauthorized", 401, 2, "需要认证"),
    "forbidden": ErrorSpec("forbidden", 403, 2, "禁止访问"),
    "bad_host": ErrorSpec("bad_host", 403, 2, "Host 不被允许"),
    "bad_origin": ErrorSpec("bad_origin", 403, 2, "Origin 不被允许"),
    "bad_csrf": ErrorSpec("bad_csrf", 403, 2, "缺少或无效 X-CSRF-Token"),
    "path_not_allowed": ErrorSpec("path_not_allowed", 403, 2, "路径不在允许的根目录内"),
    "read_only": ErrorSpec("read_only", 403, 2, "冻结目录只读"),
    "workspace_busy": ErrorSpec("workspace_busy", 409, 2, "工作区正被其他操作占用"),
    "not_found": ErrorSpec("not_found", 404, 2, "资源不存在"),
    "missing_labels": ErrorSpec("missing_labels", 400, 2, "找不到标签文件"),
    "missing_prompt_report": ErrorSpec("missing_prompt_report", 400, 2, "找不到 prompt-report"),
    "missing_base_file": ErrorSpec("missing_base_file", 400, 2, "找不到 base-file"),
    "missing_file": ErrorSpec("missing_file", 404, 2, "文件不存在"),
    "missing_manifest": ErrorSpec("missing_manifest", 404, 2, "缺少 manifest"),
    "dir_not_found": ErrorSpec("dir_not_found", 404, 2, "目录不存在"),
    "unknown_job": ErrorSpec("unknown_job", 404, 2, "找不到任务"),
    "artifact_missing": ErrorSpec("artifact_missing", 410, 2, "产物不存在或已变化"),
    "payload_too_large": ErrorSpec("payload_too_large", 413, 2, "请求过大"),
    "confirmation_required": ErrorSpec("confirmation_required", 409, 2, "需要确认"),
    "conflict": ErrorSpec("conflict", 409, 2, "状态冲突"),
    "external_edit": ErrorSpec("external_edit", 409, 2, "labels.tsv 已被外部修改，请重新载入后再提交"),
    "plan_drift": ErrorSpec("plan_drift", 409, 2, "搬运计划已变化，请重新预览"),
    "output_not_empty": ErrorSpec("output_not_empty", 409, 2, "输出目录非空"),
    "job_finished": ErrorSpec("job_finished", 409, 2, "任务已结束"),
    "target_exists": ErrorSpec("target_exists", 409, 2, "目标文件已存在"),
    "model_error": ErrorSpec("model_error", 400, 2, "模型操作失败"),
    "apply_partial": ErrorSpec("apply_partial", 500, 2, "搬运部分失败"),
    "service_failed": ErrorSpec("service_failed", 500, 2, "内部错误"),
}


class ServiceError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        field_errors: dict[str, list[str]] | None = None,
        http_status: int | None = None,
        exit_code: int | None = None,
    ):
        super().__init__(message)
        self.code = code or "service_failed"
        spec = ERRORS.get(self.code, ERRORS["service_failed"])
        self.http_status = http_status if http_status is not None else spec.http_status
        self.exit_code = exit_code if exit_code is not None else spec.exit_code
        self.details = details or {}
        self.field_errors = field_errors or {}

    def payload(self) -> dict[str, Any]:
        data: dict[str, Any] = {"ok": False, "code": self.code, "message": str(self), "exit_code": self.exit_code}
        if self.details:
            data["details"] = self.details
        if self.field_errors:
            data["field_errors"] = self.field_errors
        return data


def error_dict(code: str, message: str | None = None, **extra: Any) -> dict[str, Any]:
    spec = ERRORS.get(code, ERRORS["service_failed"])
    payload: dict[str, Any] = {
        "ok": False,
        "code": spec.code,
        "message": message or spec.message,
        "exit_code": spec.exit_code,
    }
    payload.update(extra)
    return payload
