import requests
from base64 import b64encode
from bs4 import BeautifulSoup
import re
import hashlib
import paramiko
from time import sleep
import urllib.parse


def basic_auth(username, password):
    token = b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def insert_between_automata(old_text: str, insert_text: str):
    if "_automata" not in old_text:
        return old_text
    start_marker = "#start_automata"
    end_marker = "#end_automata"

    start = 0
    end = 0
    for line in old_text.split("\n"):
        if start_marker in line:
            start = end + 1
        elif end_marker in line:
            break
        end += 1
    result = old_text.split("\n")
    result = result[:start] + insert_text.split("\n") + result[end:]
    return "\n".join(result)


def process_file(file: str, user_dict: dict):
    dict_tags = {"": ["empty"]}
    for user in user_dict:
        key = user_dict[user]
        if key in dict_tags:
            dict_tags[key].append(user)
        else:
            dict_tags[key] = [user]
    find_tag = None
    lines = file.split("\n")
    for i in range(len(lines)):
        line = lines[i]
        if "###" in line:
            if line.strip("###").strip() in dict_tags:
                find_tag = line.strip("###").strip()
            else:
                find_tag = ""
        elif find_tag is not None:
            if "bandlim" in line:
                l = line.split(" ")
                l[2] = ",".join(sorted(dict_tags[find_tag]))
                lines[i] = " ".join(l)
            else:
                find_tag = None
    return "\n".join(lines)


class Proxy:
    __slots__ = [
        "ip",
        "port_http",
        "port_socks",
        "headers_http",
        "login_ssh",
        "password_ssh",
        "users_auth",
        "sftp_connect",
        "ssh",
    ]

    def __init__(
        self,
        ip: str,
        port_http: int,
        login_http: str,
        password_http: str,
        login_ssh: str,
        password_ssh: str,
        port_socks: int,
    ):
        self.headers_http = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Authorization": basic_auth(login_http, password_http),
            "Cache-Control": "max-age=0",
            "Connection": "keep-alive",
            "DNT": "1",
            "Upgrade-Insecure-Requests": "1",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
        }
        self.ip = ip
        self.port_http = port_http
        self.login_ssh = login_ssh
        self.password_ssh = password_ssh
        self.port_socks = port_socks
        self.users_auth = {}
        self.sftp_connect = None
        try:
            self.sftp_connect = self.generate_SFTP_client()
        except:
            print("Ошибка при подключении к SFTP серверу")
            self.sftp_connect = None
        return

    def generate_SFTP_client(self) -> paramiko.SFTPClient:
        if self.sftp_connect and (
            not self.sftp_connect.get_channel()
            or not self.sftp_connect.get_channel().active
        ):
            self.sftp_connect.get_channel().close()
            self.sftp_connect.close()
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        sftp = None
        while sftp == None:
            ssh.connect(
                hostname=self.ip,
                port=22,
                username=self.login_ssh,
                password=self.password_ssh,
                look_for_keys=False,
                allow_agent=False,
            )
            sftp = ssh.open_sftp()
        self.ssh = ssh
        return sftp

    def getSFTPfile(self, patch: str) -> str:
        if self.sftp_connect is None:
            print("Ошибка прокси: нет SFTP соединения")
            return ""
        file = None
        sftp = self.sftp_connect
        if sftp is None or sftp.get_channel() is None or not sftp.get_channel().active:
            self.sftp_connect = self.generate_SFTP_client()
            sftp = self.sftp_connect
        while file == None:
            try:
                file = sftp.open(patch)
                file = file.read()
                file = file.decode()
            except FileNotFoundError as e:
                file = ""
                break
            except Exception as e:
                sleep(30)
                self.sftp_connect = self.generate_SFTP_client()
                sftp = self.sftp_connect
        return file

    def get_all_config(self) -> str:
        """Получить полный, не обрезанный конфиг"""

        response = requests.get(
            f"http://{self.ip}:{self.port_http}/F",
            headers=self.headers_http,
            verify=False,
            proxies=[],
        ).text
        html = BeautifulSoup(response, "html.parser")
        return html.find("form").get_text()

    def put_new_config(self, conf: str):
        """Вставить новый конфиг заместо старого"""
        r = requests.post(
            f"http://{self.ip}:{self.port_http}/U",
            headers=self.headers_http,
            data=urllib.parse.urlencode({"conffile": conf}),
            verify=False,
            proxies=[],
        )

    def update_config(self, need_auto_pull_config=True):
        """Вызвать обновление конфигурации"""
        if need_auto_pull_config:
            all_config = self.get_all_config()
            new_config = process_file(all_config, self.users_auth)
            if all_config != new_config:
                self.put_new_config(new_config)
            else:
                return
        # requests.get(
        #     f"http://{self.ip}:{self.port_http}/R",
        #     headers=self.headers_http,
        #     verify=False,
        # )

    def get_user_auth(self) -> str:
        if self.sftp_connect is None:
            print("Ошибка прокси: нет SFTP соединения")
            return ""
        """Возвращает полное содержание файла с пользователями"""
        return self.getSFTPfile("/3proxy/.proxyauth")

    def set_user_auth(self, logins: list[str], dust: str):
        if self.sftp_connect is None:
            print("Ошибка прокси: нет SFTP соединения")
            return
        """Задать список пользователей, которые имеют доступ к прокси"""
        data = []
        for login in sorted(logins):
            data.append(
                f"{login}:CL:{hashlib.md5(str(login + dust).encode()).hexdigest()}"
            )
        data = "\n".join(data)
        users = self.get_user_auth()
        new_users = insert_between_automata(users, data)
        if new_users != users:
            with self.generate_SFTP_client().open("/3proxy/.proxyauth", "w") as f:
                f.write(new_users)
        return

    def update(self, dust: str):
        """Штатно обновить пользователей и их настройки"""
        if len(self.users_auth) > 4:
            self.update_auth(dust)
            self.update_config(need_auto_pull_config=True)

    def update_auth(self, dust: str):
        if self.sftp_connect is None:
            print("Ошибка прокси: нет SFTP соединения")
            return
        """Штатно обновить пользователей, имеющих доступ к прокси"""
        self.set_user_auth(self.users_auth.keys(), dust)
