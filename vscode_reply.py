"""Send through the existing Codex connection in VS Code, without UI navigation."""

from bridge_client import BridgeError, send_reply


class ReplyError(RuntimeError):
    pass


class ReplyUnconfirmed(ReplyError):
    pass


def relay_reply(thread_id: str, text: str, context: dict, *, cancelled=None):
    if context.get("source") != "VS Code":
        raise ReplyError("此聊天由其他客户端占用，请在原客户端回复，草稿已保留。")
    try:
        return send_reply(thread_id, text, cancelled=cancelled)
    except BridgeError as exc:
        if exc.code == "unconfirmed":
            raise ReplyUnconfirmed(str(exc)) from exc
        raise ReplyError(str(exc)) from exc
