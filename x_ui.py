import requests
import json
import time
import uuid
from typing import Optional, List, Dict, Any
from urllib.parse import quote


class XuiAPIError(RuntimeError):
    pass


class XuiAPI:
    """
    Клиент для 3x-ui / x-ui panel API (адрес вида http://host:2053).
    Методы соответствуют эндпоинтам из переданной тобой документации.
    """

    def __init__(
        self,
        panel_url: str,
        username: str,
        password: str,
        timeout: int = 10,
        auto_login: bool = True,
    ):
        """
        :param panel_url: полный URL панели с портом, напр. "http://localhost:2053"
        :param username: логин панели
        :param password: пароль панели
        :param timeout: таймаут запросов (сек)
        :param auto_login: при создании попытается залогиниться автоматически
        """
        self.base = panel_url.rstrip("/")
        self.username = username
        self.password = password
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})
        if auto_login:
            self.login()

    # ---------- Авторизация ----------
    def login(self) -> Dict[str, Any]:
        """POST /login -> сохраняет cookie session в self.session.cookies"""
        url = f"{self.base}/login"
        resp = self.session.post(
            url,
            data={"username": self.username, "password": self.password},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("success", False):
            raise XuiAPIError(f"Login failed: {data}")
        # проверим, что cookie session установлен (информативно)
        if "session" not in self.session.cookies:
            # иногда панель устанавливает cookie с доменом/путём; не фатально, но полезно предупредить
            # всё равно считаем авторизацию успешной, если API вернул success=True
            pass
        return data

    def _ensure_logged_in(self) -> None:
        if "session" not in self.session.cookies:
            self.login()

    # ---------- Вспомогательные парсеры ----------
    @staticmethod
    def _parse_settings(settings_field: Any) -> Dict[str, Any]:
        """settings может быть строкой JSON или уже dict; возвращаем dict"""
        if not settings_field:
            return {}
        if isinstance(settings_field, dict):
            return settings_field
        if isinstance(settings_field, str):
            s = settings_field.strip()
            if not s:
                return {}
            try:
                return json.loads(s)
            except Exception as e:
                # если parse не вернул — пробуем заменить одинарные слэши/новые строки (устойчивее)
                return json.loads(s)
        raise XuiAPIError("Unknown settings format")

    @staticmethod
    def _dump_settings(obj: Dict[str, Any]) -> str:
        """Возвращаем компактную строку JSON для поля settings"""
        return json.dumps(obj, separators=(",", ":"))

    @staticmethod
    def _extract_list_from_response(resp_json: Any) -> List[Dict[str, Any]]:
        """Универсально достаёт список inbounds из ответа /inbounds/list"""
        if isinstance(resp_json, list):
            return resp_json
        if isinstance(resp_json, dict):
            # стандартный ответ: { "success": true, "msg":"", "obj": [ ... ] }
            for key in ("obj", "data", "list", "inbounds", "rows", "items"):
                val = resp_json.get(key)
                if isinstance(val, list):
                    return val
        raise XuiAPIError("Unexpected list response format")

    # ---------- Endpoints: Inbounds ----------
    def list_inbounds(self) -> List[Dict[str, Any]]:
        """GET /panel/api/inbounds/list"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/list"
        resp = self.session.get(url, timeout=self.timeout)
        resp.raise_for_status()
        return self._extract_list_from_response(resp.json())

    def get_inbound(self, inbound_id: int) -> Dict[str, Any]:
        """GET /panel/api/inbounds/get/{inboundId}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/get/{inbound_id}"
        resp = self.session.get(url, timeout=self.timeout)
        resp.raise_for_status()
        j = resp.json()
        if not j.get("success", False):
            raise XuiAPIError(f"get_inbound failed: {j}")
        return j.get("obj", {})

    def add_inbound(self, inbound_payload: Dict[str, Any]) -> Dict[str, Any]:
        """POST /panel/api/inbounds/add -- body: full inbound object (settings/streamSettings etc.)"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/add"
        resp = self.session.post(url, json=inbound_payload, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def update_inbound(
        self, inbound_id: int, inbound_payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """POST /panel/api/inbounds/update/{inboundId}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/update/{inbound_id}"
        resp = self.session.post(url, json=inbound_payload, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def delete_inbound(self, inbound_id: int) -> Dict[str, Any]:
        """POST /panel/api/inbounds/del/{inboundId}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/del/{inbound_id}"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    # ---------- Endpoints: Clients ----------
    def add_client(
        self, inbound_id: int, clients: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        POST /panel/api/inbounds/addClient
        body: { "id": inbound_id, "settings": "<stringified JSON with clients array>" }
        clients: список client-объектов (обычно 1 элемент)
        """
        self._ensure_logged_in()
        payload = {
            "id": inbound_id,
            "settings": self._dump_settings({"clients": clients}),
        }
        url = f"{self.base}/panel/api/inbounds/addClient"
        resp = self.session.post(url, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def update_client(
        self, client_uuid: str, inbound_id: int, clients: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        POST /panel/api/inbounds/updateClient/{uuid}
        :param client_uuid: UUID клиента (тот, который внутри settings[].id)
        :param inbound_id: numeric id inbound'а (поле inbound.id)
        :param clients: список client-объектов для обновления (обычно 1 элемент)
        """
        self._ensure_logged_in()
        payload = {
            "id": inbound_id,
            "settings": self._dump_settings({"clients": clients}),
        }
        url = f"{self.base}/panel/api/inbounds/updateClient/{client_uuid}"
        resp = self.session.post(url, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def del_client(self, inbound_id: int, client_uuid: str) -> Dict[str, Any]:
        """POST /panel/api/inbounds/{inboundId}/delClient/{uuid}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/{inbound_id}/delClient/{client_uuid}"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def get_client_traffics(self, email: str) -> Dict[str, Any]:
        """GET /panel/api/inbounds/getClientTraffics/{email}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/getClientTraffics/{email}"
        resp = self.session.get(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def get_client_traffics_by_id(self, uuid_str: str) -> Dict[str, Any]:
        """GET /panel/api/inbounds/getClientTrafficsById/{uuid}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/getClientTrafficsById/{uuid_str}"
        resp = self.session.get(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def client_ips(self, email: str) -> Dict[str, Any]:
        """POST /panel/api/inbounds/clientIps/{email}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/clientIps/{email}"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def clear_client_ips(self, email: str) -> Dict[str, Any]:
        """POST /panel/api/inbounds/clearClientIps/{email}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/clearClientIps/{email}"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    # ---------- Traffics / housekeeping ----------
    def reset_all_traffics(self) -> Dict[str, Any]:
        """POST /panel/api/inbounds/resetAllTraffics"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/resetAllTraffics"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def reset_all_client_traffics(self, inbound_id: int) -> Dict[str, Any]:
        """POST /panel/api/inbounds/resetAllClientTraffics/{inboundId}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/resetAllClientTraffics/{inbound_id}"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def reset_client_traffic(self, inbound_id: int, email: str) -> Dict[str, Any]:
        """POST /panel/api/inbounds/{inboundId}/resetClientTraffic/{email}"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/{inbound_id}/resetClientTraffic/{email}"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def del_depleted_clients(self, inbound_id: Optional[int] = None) -> Dict[str, Any]:
        """
        POST /panel/api/inbounds/delDepletedClients/{inboundId}
        Если inbound_id=None -> вызываем без id (удаляет по всем inbound'ам)
        """
        self._ensure_logged_in()
        if inbound_id is None:
            url = f"{self.base}/panel/api/inbounds/delDepletedClients/"
        else:
            url = f"{self.base}/panel/api/inbounds/delDepletedClients/{inbound_id}"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def onlines(self) -> Dict[str, Any]:
        """POST /panel/api/inbounds/onlines"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/onlines"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def create_backup(self) -> Dict[str, Any]:
        """POST /panel/api/inbounds/createbackup"""
        self._ensure_logged_in()
        url = f"{self.base}/panel/api/inbounds/createbackup"
        resp = self.session.post(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    # ---------- Утилиты для поиска/изменения клиентов внутри inbound ----------
    def find_inbound_by_remark(
        self, remark: str, case_sensitive: bool = True
    ) -> Optional[Dict[str, Any]]:
        """Ищет inbound по remark (по умолчанию чувствительно к регистру)."""
        inbounds = self.list_inbounds()
        for inbound in inbounds:
            r = inbound.get("remark", "")
            if (r == remark) if case_sensitive else (r.lower() == remark.lower()):
                return inbound
        return None

    def get_clients_from_inbound(self, inbound: Dict[str, Any]) -> List[Dict[str, Any]]:
        settings = self._parse_settings(inbound.get("settings", "{}"))
        clients = settings.get("clients", [])
        return clients if isinstance(clients, list) else []

    def find_client_in_inbound(
        self, inbound: Dict[str, Any], email: str
    ) -> Optional[Dict[str, Any]]:
        """Ищет клиента по email (в settings.clients). Возвращает сам словарь клиента или None."""
        clients = self.get_clients_from_inbound(inbound)
        for c in clients:
            if c.get("email") == email:
                return c
        # fallback: иногда панель отдаёт clientStats с другим форматом
        client_stats = inbound.get("clientStats", [])
        for cs in client_stats or []:
            if cs.get("email") == email:
                # clientStats может не содержать UUID; возвращаем cs (пользователь захочет возможно дополнительный поиск)
                return cs
        return None

    def _parse_json_field(self, field) -> Dict[str, Any]:
        """Парсит поле, которое может быть dict или строкой JSON. Возвращает dict."""
        if not field:
            return {}
        if isinstance(field, dict):
            return field
        if isinstance(field, str):
            s = field.strip()
            if not s:
                return {}
            try:
                return json.loads(s)
            except json.JSONDecodeError:
                # на всякий случай попытка заменить кавычки — редко нужно, но иногда встречается
                try:
                    return json.loads(s.replace("'", '"'))
                except Exception:
                    return {}
        return {}

    # ---------- Высокоуровневые методы ----------
    def extend_or_create_user(
        self,
        email: str,
        remark: str = "VTR HG",
        days: int = 7,
        case_sensitive_remark: bool = True,
    ) -> Dict[str, Any]:
        """
        Если клиент с email существует в inbound с remark == remark => обновить expiryTime на now + days
        Иначе создать клиента в этом inbound с сроком days.
        Возвращает dict с info и raw api response.
        """
        self._ensure_logged_in()

        inbound = self.find_inbound_by_remark(
            remark, case_sensitive=case_sensitive_remark
        )
        if inbound is None:
            raise XuiAPIError(f"Inbound with remark='{remark}' not found")

        inbound_id = inbound.get("id")
        if inbound_id is None:
            raise XuiAPIError("Inbound has no numeric 'id' field")

        clients = self.get_clients_from_inbound(inbound)
        found_client = None
        for c in clients:
            if c.get("email") == email:
                found_client = c
                break

        expiry_ms = int((time.time() + days * 24 * 3600) * 1000)

        if found_client:
            # Обновляем только этого клиента через updateClient/{client_uuid}
            client_uuid = found_client.get("id")
            if not client_uuid:
                # если в settings нет uuid — создаём полное обновление inbound (опасно для гонок)
                # но сначала попробуем получить clientStats чтобы взять id
                raise XuiAPIError(
                    "Existing client has no 'id' (UUID) in settings; cannot call updateClient safely"
                )
            # создаём копию и правим expiryTime
            updated = dict(found_client)
            updated["expiryTime"] = expiry_ms
            api_resp = self.update_client(client_uuid, inbound_id, [updated])
            return {
                "action": "updated",
                "email": email,
                "inbound_id": inbound_id,
                "client_uuid": client_uuid,
                "expiry_ms": expiry_ms,
                "api_response": api_resp,
            }
        else:
            # Создаём нового клиента через addClient
            new_client = {
                "id": str(uuid.uuid4()),
                "flow": "",
                "email": email,
                "limitIp": 0,
                "totalGB": 0,
                "expiryTime": expiry_ms,
                "enable": True,
                "tgId": "",
                "subId": "",
                "reset": 0,
            }
            api_resp = self.add_client(inbound_id, [new_client])
            return {
                "action": "created",
                "email": email,
                "inbound_id": inbound_id,
                "client_uuid": new_client["id"],
                "expiry_ms": expiry_ms,
                "api_response": api_resp,
            }

    def get_client_link(
        self, email: str, remark: str = "VTR HG", host: str | None = None
    ) -> str | None:
        """
        Возвращает vless-ссылку для клиента (или None, если не найден).
        Параметры берутся из inbound (port, streamSettings -> realitySettings и т.д.).
        """
        inbounds = self.list_inbounds()
        for inbound in inbounds:
            if remark not in inbound.get("remark", ""):
                continue

            # settings и streamSettings могут быть строкой — парсим
            settings = self._parse_json_field(inbound.get("settings", "{}"))
            clients = settings.get("clients", []) or []
            client = next((c for c in clients if c.get("email") == email), None)
            if not client:
                continue

            # ид клиента (UUID)
            client_id = client.get("id") or str(uuid.uuid4())

            # порт/хост
            port = inbound.get("port")
            if port is None:
                raise RuntimeError("Inbound не содержит поля 'port'")

            # host: если явно не передали — берём listen или домен из base
            if host is None:
                host = inbound.get("listen") or (
                    self.base.split("://", 1)[-1].split(":", 1)[0]
                )

            # streamSettings может быть JSON-string или dict
            stream = self._parse_json_field(inbound.get("streamSettings", "{}"))

            # security: если не указано, полагаемся на realitySettings наличие
            security = stream.get("security")
            if not security:
                security = "reality" if stream.get("realitySettings") else "none"

            reality = self._parse_json_field(stream.get("realitySettings", {}))
            # в некоторых версиях publicKey/fingerprint находятся внутри reality['settings']
            reality_settings_inner = (
                self._parse_json_field(reality.get("settings", {})) if reality else {}
            )

            pbk = (
                reality_settings_inner.get("publicKey")
                or reality.get("publicKey")
                or ""
            )
            fp = (
                reality_settings_inner.get("fingerprint")
                or reality.get("fingerprint")
                or "chrome"
            )
            # sni: берем первый serverName если есть, иначе из inner.settings.serverName
            sni = None
            if isinstance(reality.get("serverNames"), list) and reality.get(
                "serverNames"
            ):
                sni = reality.get("serverNames")[0]
            sni = sni or reality_settings_inner.get("serverName") or ""

            # sid: берём первый shortId если есть
            sid = ""
            if isinstance(reality.get("shortIds"), list) and reality.get("shortIds"):
                sid = reality.get("shortIds")[0]
            sid = sid or reality.get("shortId") or ""

            spx = reality_settings_inner.get("spiderX") or reality.get("spiderX") or "/"

            # fragment: remark + '-' + email (как в твоём примере). Кодируем.
            fragment = quote(f"{remark}-{email}", safe="")

            # Собираем query-параметры — заполняем пустыми значениями, если нет
            qs = (
                f"type=grpc&serviceName=&authority="
                f"&security={quote(security)}"
                f"&pbk={quote(pbk)}"
                f"&fp={quote(fp)}"
                f"&sni={quote(sni)}"
                f"&sid={quote(sid)}"
                f"&spx={quote(spx)}"
            )

            return f"vless://{client_id}@{host}:{port}?{qs}#{fragment}"

        return None
