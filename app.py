import json
import os
import sys
from pathlib import Path
from runtime_paths import packaged_data_dir
from app_version import VERSION as APP_VERSION
from localization import gettext as _, init_localization
import service_catalog as catalog
from datetime import date, datetime
import uuid
from flask import Flask, render_template, request, redirect, url_for, make_response, send_from_directory, jsonify, flash, abort, session, send_file, get_flashed_messages
from dotenv import load_dotenv
from cryptography.fernet import Fernet, InvalidToken
from werkzeug.utils import secure_filename
from werkzeug.serving import ThreadedWSGIServer
import socketserver


class _LocalWSGIServer(ThreadedWSGIServer):
    """Threaded server that binds without a reverse DNS lookup.

    http.server.HTTPServer.server_bind() calls socket.getfqdn(host). On some Macs
    (and on macOS CI runners) resolving 127.0.0.1 takes several seconds, so the
    desktop window gave up waiting and opened a wrong address.
    """

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port


def make_server(host, port, app, threaded=True):
    return _LocalWSGIServer(host, port, app)
import requests
from urllib.parse import urlparse
import copy
import threading
import subprocess
import shutil
import webview
import signal
import logging
import re
from jinja2 import Environment, FileSystemLoader, select_autoescape
from jinja2.ext import do as DoExtension
try:
    from yubikey_auth import check_internet_connection
except Exception:
    def check_internet_connection(timeout: float = 0.5):
        return False
import sys
import socket
import time

# Handle Windows console encoding for non-encodable characters (e.g., emojis)
try:
    if os.name == 'nt':
        for _name in ('stdout', 'stderr'):
            _stream = getattr(sys, _name, None)
            if _stream is not None and hasattr(_stream, 'reconfigure'):
                _stream.reconfigure(errors='replace')
except Exception:
    pass

# Улучшенная загрузка .env файла для работы в дистрибутиве
def load_env_file():
    """Загружает .env файл из различных возможных мест."""
    from pathlib import Path
    import os
    
    if getattr(sys, 'frozen', False):
        env_path = packaged_data_dir() / '.env'
        if env_path.is_file():
            load_dotenv(env_path)
            return True
        return False

    # Список возможных путей к .env файлу
    possible_paths = []
    
    # 1. Текущая директория (для разработки)
    possible_paths.append(Path.cwd() / ".env")
    
    # 2. Директория приложения (для дистрибутива)
    if getattr(sys, 'frozen', False):
        # Если приложение запаковано
        if sys.platform == 'darwin':  # macOS
            # В .app бандле
            app_bundle = Path(sys.executable).parent.parent.parent
            possible_paths.append(app_bundle / "Contents" / "Resources" / ".env")
            # В пользовательской директории
            user_env = Path.home() / "Library" / "Application Support" / "AllManagerC" / ".env"
            possible_paths.append(user_env)
            # В директории приложения
            app_dir = Path(sys.executable).parent
            possible_paths.append(app_dir / ".env")
        elif sys.platform == 'win32':  # Windows
            # Основной путь для .exe — директория данных пользователя
            from pathlib import Path as _P
            possible_paths.append(_P(os.environ.get('APPDATA', str(Path.home()))) / 'AllManagerC' / '.env')
            # Рядом с исполняемым файлом
            possible_paths.append(Path(sys.executable).parent / '.env')
        else:
            # Linux и др.: ~/.local/share/AllManagerC/.env и рядом с exe
            possible_paths.append(Path.home() / '.local' / 'share' / 'AllManagerC' / '.env')
            possible_paths.append(Path(sys.executable).parent / '.env')
    
    # 3. Директория скрипта
    script_dir = Path(__file__).parent
    possible_paths.append(script_dir / ".env")
    
    # 4. Родительская директория
    parent_dir = Path(__file__).parent.parent
    possible_paths.append(parent_dir / ".env")
    
    # Пытаемся загрузить .env из каждого возможного места
    for env_path in possible_paths:
                print(f"🔍 Проверяем путь: {env_path} {'✅' if env_path.exists() else '❌'}")
                if env_path.exists():
                    print(f"📁 Найден .env файл: {env_path}")
                    load_dotenv(env_path)
                    return True
    
    print(f"❌ .env файл не найден в следующих местах:")
    for path in possible_paths:
        print(f"   - {path} {'✅' if path.exists() else '❌'}")
    
    return False

# Загружаем .env файл
load_env_file()

app = Flask(__name__)
init_localization(app)
# Уникальное имя cookie для сессии, чтобы не пересекаться с другими приложениями на 127.0.0.1
app.config['SESSION_COOKIE_NAME'] = 'allmanagerc_session'

# Включаем расширение 'do' для использования в шаблонах Jinja2
app.jinja_env.add_extension(DoExtension)

# Функция для определения директории для хранения данных
def get_app_data_dir():
    """
    Возвращает директорию для хранения пользовательских данных приложения.
    Учитывает различие между режимом разработки и запакованным приложением.
    """
    if getattr(sys, 'frozen', False):
        directory = packaged_data_dir()
        (directory / 'data').mkdir(parents=True, exist_ok=True)
        (directory / 'uploads').mkdir(exist_ok=True)
        return str(directory)

    # Определяем, запущено ли приложение как пакет
    is_frozen = getattr(sys, 'frozen', False)
    
    # Имя директории приложения
    app_name = "AllManagerC"
    
    if is_frozen:  # Приложение запущено как .app или .exe
        if sys.platform == 'darwin':  # macOS
            # ~/Library/Application Support/AllManager
            app_data_dir = os.path.join(
                os.path.expanduser("~"), 
                "Library", "Application Support", 
                app_name
            )
        elif sys.platform == 'win32':  # Windows
            # %APPDATA%\AllManager
            app_data_dir = os.path.join(
                os.environ.get('APPDATA', os.path.expanduser("~")),
                app_name
            )
        else:  # Linux и другие системы
            # ~/.local/share/AllManager
            app_data_dir = os.path.join(
                os.path.expanduser("~"),
                ".local", "share",
                app_name
            )
    else:
        # В режиме разработки используем локальные пути,
        # а для инсталлятора на Windows — Roaming (если установлен признак сборки)
        app_data_dir = os.path.join(os.getcwd())
        try:
            if os.name == 'nt' and (os.getenv('ALLMANAGERC_INSTALLED') == '1' or getattr(sys, 'frozen', False)):
                app_name = "AllManagerC"
                app_data_dir = os.path.join(os.environ.get('APPDATA', os.path.expanduser("~")), app_name)
        except Exception:
            pass
    
    # Создаем директории для данных и загрузок
    os.makedirs(os.path.join(app_data_dir, "data"), exist_ok=True)
    os.makedirs(os.path.join(app_data_dir, "uploads"), exist_ok=True)
    
    return app_data_dir

# --- НОВАЯ ЛОГИКА ИНИЦИАЛИЗАЦИИ КОНФИГА ---
APP_DATA_DIR = get_app_data_dir()
app.config['APP_DATA_DIR'] = APP_DATA_DIR
is_frozen = getattr(sys, 'frozen', False)

# --- ИНИЦИАЛИЗАЦИЯ YubiKey ---
try:
    from yubikey_auth import init_yubikey_auth
    # Убеждаемся, что директория существует
    os.makedirs(APP_DATA_DIR, exist_ok=True)
    print(f"📁 APP_DATA_DIR: {APP_DATA_DIR}")
    
    yubikey_auth = init_yubikey_auth(APP_DATA_DIR)
    if yubikey_auth:
        print("✅ YubiKey аутентификация инициализирована")
        print(f"   - Enabled: {yubikey_auth.enabled}")
        print(f"   - Keys count: {len(yubikey_auth.keys)}")
    else:
        print("⚠️ YubiKey аутентификация не инициализирована")
        yubikey_auth = None
except ImportError as e:
    print(f"⚠️ Модуль yubikey_auth не найден: {e}")
    print("⚠️ YubiKey аутентификация отключена.")
    yubikey_auth = None
except Exception as e:
    print(f"❌ Ошибка инициализации YubiKey: {e}")
    print("⚠️ YubiKey аутентификация отключена.")
    yubikey_auth = None

# Путь к конфигу в директории данных пользователя
user_config_path = Path(APP_DATA_DIR) / 'config.json'

def load_config_from_path(path):
    """Загружает JSON конфиг из указанного пути."""
    if not path.exists():
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return None

# Шаг 1: Загрузить "эталонный" конфиг из бандла (если применимо)
bundle_config = None
if is_frozen:
    try:
        # sys._MEIPASS - это специальный путь, который PyInstaller создает в собранном приложении
        bundle_config_path = Path(sys._MEIPASS) / 'config.json'
        bundle_config = load_config_from_path(bundle_config_path)
    except Exception as e:
        print(f"Не удалось найти или загрузить эталонный конфиг: {e}")

# Шаг 2: Загрузить пользовательский конфиг
user_config = load_config_from_path(user_config_path)

# Шаг 3: Определить, какой конфиг использовать и нужно ли обновление
final_config = {}
if user_config is None and bundle_config is not None:
    # Случай 1: У пользователя нет конфига, копируем из бандла
    print(f"Пользовательский конфиг не найден. Копирование из {bundle_config_path}")
    try:
        shutil.copy(bundle_config_path, user_config_path)
        final_config = bundle_config
    except Exception as e:
        print(f"Ошибка копирования конфига: {e}")
        final_config = {} # Используем пустой, чтобы избежать сбоя
elif bundle_config is not None and user_config is not None:
    # Случай 2: Оба конфига есть. Сравниваем и обновляем.
    bundle_version = bundle_config.get('app_info', {}).get('version', '0.0.0')
    user_version = user_config.get('app_info', {}).get('version', '0.0.0')

    def numeric_version(value):
        try:
            parts = tuple(int(part) for part in value.split('.'))
            return parts if len(parts) == 3 else (0, 0, 0)
        except (ValueError, AttributeError):
            return (0, 0, 0)

    if numeric_version(bundle_version) > numeric_version(user_version):
        print(f"Найдена новая версия ({bundle_version} > {user_version}). Обновление конфига.")
        # Обновляем информацию о приложении, сохраняя остальные настройки пользователя
        user_config['app_info'] = bundle_config['app_info']
        final_config = user_config
        # Сохраняем обновленный конфиг
        try:
            with open(user_config_path, 'w', encoding='utf-8') as f:
                json.dump(user_config, f, indent=2, ensure_ascii=False)
        except IOError as e:
            print(f"Ошибка сохранения обновленного конфига: {e}")
    else:
        # Версия не новее, используем конфиг пользователя как есть
        final_config = user_config
else:
    # Случай 3: Используем конфиг пользователя (или пустой, если его нет и нет бандла)
    final_config = user_config if user_config is not None else {}
    if not is_frozen and not user_config_path.exists():
        print(f"ВНИМАНИЕ: {user_config_path} не найден в режиме разработки. Будет создан пустой.")
        # Создаем пустой файл, чтобы избежать ошибок при последующих сохранениях
        with open(user_config_path, 'w', encoding='utf-8') as f:
            json.dump({}, f)

# Загрузка основной конфигурации в Flask
app.config.update(final_config)


# Version belongs to the running build, not to a mutable user profile.
app.config.setdefault('app_info', {})['version'] = APP_VERSION
app.config['app_info'].setdefault('developer', 'AI Manager Team')

# Добавим фильтр для Jinja2
def format_datetime_filter(iso_str):
    """Jinja фильтр для форматирования ISO-строки с датой и временем."""
    if not iso_str:
        return "N/A"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime('%Y-%m-%d %H:%M')
    except (ValueError, TypeError):
        return iso_str

app.jinja_env.filters['format_datetime'] = format_datetime_filter

@app.context_processor
def inject_app_info():
    """Инжектирует информацию о приложении во все шаблоны."""
    return {'app_info': app.config.get('app_info', {})}

# Ключ сессии задаётся ниже, в _ensure_session_secret()

# Устанавливаем пути относительно директории данных приложения
app.config['UPLOAD_FOLDER'] = os.path.join(APP_DATA_DIR, 'uploads')
# Расширяем разрешенные расширения для зашифрованных данных
app.config['ALLOWED_EXTENSIONS'] = {'txt', 'rtf', 'md', 'pdf', 'png', 'jpg', 'jpeg', 'enc'}

# Убедимся, что папки для загрузок и данных существуют

# --- НАСТРОЙКИ БЕЗОПАСНОСТИ ---
# Ограничение доступа по IP (только локальный доступ)
ALLOWED_IPS = ["127.0.0.1", "::1"]  # localhost и IPv6 localhost

# Настройка логирования безопасности
try:
    from security_logger import setup_security_logger, log_security_event
    security_logger = setup_security_logger()
    print("✅ Логгер безопасности инициализирован")
except ImportError:
    print("⚠️ Модуль security_logger не найден. Логирование безопасности отключено.")
    def log_security_event(event_type, details, ip_address=None):
        print(f"🔒 SECURITY: {event_type} - {details} - IP: {ip_address}")
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(os.path.join(APP_DATA_DIR, 'data'), exist_ok=True)

@app.context_processor
def inject_request():
    return {'request': request}

@app.context_processor
def inject_service_urls():
    # Инжектируем URL-адреса сервисов и путь к активному файлу данных
    return {
        'service_urls': app.config.get('service_urls', {}),
        'active_data_file': get_active_data_path()  # Используем полный абсолютный путь
    }

@app.context_processor
def inject_yubikey_status():
    """Инжектирует статус YubiKey во все шаблоны с улучшенной обработкой ошибок."""
    try:
        # Проверяем, есть ли активный контекст запроса
        from flask import has_request_context
        if not has_request_context():
            print("⚠️ inject_yubikey_status вызван вне контекста запроса")
            return {
                'yubikey_status': {
                    'available': yubikey_auth is not None,
                    'enabled': yubikey_auth.enabled if yubikey_auth else False,
                    'authenticated': False,  # Безопасное значение вне контекста
                    'keys_count': len(yubikey_auth.get_keys()) if yubikey_auth else 0
                }
            }
        
        yubikey_status = {
            'available': yubikey_auth is not None,
            'enabled': yubikey_auth.enabled if yubikey_auth else False,
            'authenticated': yubikey_auth.is_authenticated() if yubikey_auth else False,
            'keys_count': len(yubikey_auth.get_keys()) if yubikey_auth else 0,
            'pin_configured': yubikey_auth.has_secret_pin() if yubikey_auth else False,
            'pin_length': yubikey_auth.secret_pin_length() if yubikey_auth else 0
        }
        return {'yubikey_status': yubikey_status}
    except Exception as e:
        print(f"⚠️ Ошибка в inject_yubikey_status: {e}")
        # Возвращаем безопасные значения по умолчанию
        return {
            'yubikey_status': {
                'available': False,
                'enabled': False,
                'authenticated': False,
                'keys_count': 0
            }
        }

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

def check_ip_access():
    """Проверяет, разрешен ли доступ с текущего IP."""
    client_ip = request.remote_addr
    if client_ip not in ALLOWED_IPS:
        log_security_event("ACCESS_DENIED", f"IP: {client_ip}", client_ip)
        abort(403, description="Доступ запрещен с вашего IP-адреса")

LOCAL_HOSTS = {'127.0.0.1', 'localhost', '::1'}

def check_request_origin():
    """Reject requests that a web page outside this app sends to the local server."""
    try:
        host = urlparse(f'//{request.host}').hostname
        origin = request.headers.get('Origin')
        foreign_origin = bool(origin) and urlparse(origin).netloc != request.host
    except ValueError:
        host, foreign_origin = None, True
    changes_state = request.method not in ('GET', 'HEAD', 'OPTIONS') or request.endpoint == 'shutdown'
    foreign_site = request.headers.get('Sec-Fetch-Site') in ('cross-site', 'same-site')
    if host not in LOCAL_HOSTS or (changes_state and (foreign_origin or foreign_site)):
        log_security_event('CROSS_SITE_DENIED', f'{request.method} {request.path}', request.remote_addr)
        abort(403)

@app.before_request
def before_request_security():
    """Выполняется перед каждым запросом для проверки безопасности."""
    check_ip_access()
    check_request_origin()

# Динамическое требование аутентификации (независимо от декораторов маршрутов)
@app.before_request
def enforce_authentication_dynamic():
    # Разрешённые эндпоинты без входа (включая скрытый PIN-вход)
    allowed_endpoints = {
        'yubikey_login', 'yubikey_instructions', 'change_language',
        'save_ui_preferences_route',
        'secret_login', 'change_secret_pin',  # смена PIN сама проверяет вход
        'static', 'help_page', 'about_page', 'set_clipboard', 'shutdown'
    }
    ep = request.endpoint or ''

    # Модуль не инициализирован или защита выключена (UI покажет «Не защищено»)
    if yubikey_auth is None or not yubikey_auth.enabled:
        return None

    # Если ключей нет — разрешаем только настройки/мастер и статику
    if len(yubikey_auth.get_keys()) == 0 and not yubikey_auth.static_passwords:
        if ep in {'yubikey_setup', 'static', 'secret_login', 'yubikey_login', 'change_language', 'save_ui_preferences_route'}:
            return None
        session.pop('yubikey_authenticated', None)
        return redirect('/yubikey/setup')

    # Для всех остальных: если не аутентифицирован — отправляем на вход
    if ep not in allowed_endpoints and not yubikey_auth.is_authenticated():
        return redirect('/yubikey/login')
    return None

# --- NEW, ROBUST LOGIC FOR SECRET_KEY ---
SECRET_KEY = None
is_frozen = getattr(sys, 'frozen', False)

if is_frozen:
    # Если приложение собрано, ищем .env в платформа-зависимых местах
    try:
        dotenv_candidates = [Path(APP_DATA_DIR) / ".env"]
        if sys.platform == 'win32':
            # Основное место для Windows: директория данных пользователя
            dotenv_candidates.append(Path(APP_DATA_DIR) / '.env')
            # Также пробуем рядом с исполняемым файлом
            dotenv_candidates.append(Path(sys.executable).parent / '.env')
        elif sys.platform == 'darwin':
            base_path = Path(sys.executable).parent.parent / 'Resources'
            dotenv_candidates.append(base_path / '.env')
        else:
            # Linux и другие системы
            dotenv_candidates.append(Path(APP_DATA_DIR) / '.env')
            dotenv_candidates.append(Path(sys.executable).parent / '.env')
        for _p in dotenv_candidates:
            if _p.exists():
                load_dotenv(dotenv_path=_p)
                SECRET_KEY = os.getenv("SECRET_KEY")
                if SECRET_KEY:
                    break
    except Exception:
        SECRET_KEY = None
else:
    # Для разработки, ищем .env в корне проекта
    load_dotenv()
    SECRET_KEY = os.getenv("SECRET_KEY")

# Если ключ не найден, создаем новый
if not SECRET_KEY:
    try:
        # Генерируем новый ключ
        new_key = Fernet.generate_key().decode()
        SECRET_KEY = new_key
        
        # Сохраняем ключ в .env файл
        if is_frozen:
            # Для дистрибутива сохраняем в пользовательской директории
            env_file = os.path.join(APP_DATA_DIR, '.env')
        else:
            # Для разработки сохраняем в корне проекта
            env_file = '.env'
        
        with open(env_file, 'a', encoding='utf-8') as f:
            f.write(f'\nSECRET_KEY={new_key}\n')
        os.environ["SECRET_KEY"] = new_key
        
        print(f"✅ Создан новый ключ шифрования: {env_file}")
    except Exception as e:
        print(f"❌ Ошибка создания ключа: {e}")
        # Создаем временный ключ для работы
        SECRET_KEY = Fernet.generate_key().decode()

fernet = Fernet(SECRET_KEY.encode())


def _ensure_session_secret():
    """Use FLASK_SECRET_KEY from the environment or create a random one beside SECRET_KEY.

    The former fixed default allowed anyone to sign a session cookie that passes the
    YubiKey check. The new value is appended to the same .env profile once.
    """
    value = os.getenv('FLASK_SECRET_KEY')
    if value and value not in {'a-default-secret-key-for-flash', 'portable_app_key'}:
        return value
    value = os.urandom(32).hex()
    try:
        env_file = os.path.join(APP_DATA_DIR, '.env') if is_frozen else '.env'
        with open(env_file, 'a', encoding='utf-8') as f:
            f.write(f'\nFLASK_SECRET_KEY={value}\n')
    except OSError as e:
        print(f"⚠️ Не удалось сохранить FLASK_SECRET_KEY: {e}")
    os.environ['FLASK_SECRET_KEY'] = value
    return value


app.config['SECRET_KEY'] = _ensure_session_secret()

LOGIN_METHOD_CATALOG = {
    'password': {'label': 'Email / логин + пароль', 'icon': 'bi-key-fill', 'badge': 'method-password'},
    'google': {'label': 'Google', 'icon': 'bi-google', 'badge': 'method-google'},
    'apple': {'label': 'Apple ID', 'icon': 'bi-apple', 'badge': 'method-apple'},
    'github': {'label': 'GitHub', 'icon': 'bi-github', 'badge': 'method-github'},
    'microsoft': {'label': 'Microsoft', 'icon': 'bi-microsoft', 'badge': 'method-microsoft'},
    'sso': {'label': 'Корпоративный SSO', 'icon': 'bi-building-lock', 'badge': 'method-sso'},
    'passkey': {'label': 'Passkey / YubiKey', 'icon': 'bi-fingerprint', 'badge': 'method-passkey'},
    'magic_link': {'label': 'Код / ссылка на почту', 'icon': 'bi-envelope-check', 'badge': 'method-magic'},
    'api_key': {'label': 'API-ключ / токен', 'icon': 'bi-braces', 'badge': 'method-api'},
    'other': {'label': 'Другой способ', 'icon': 'bi-sliders', 'badge': 'method-other'},
}

LEGACY_OAUTH_CATALOG = {
    'cursor': {'label': 'Cursor Account', 'icon': 'bi-lightning-charge-fill', 'badge': 'method-service'},
    'openai': {'label': 'OpenAI Account', 'icon': 'bi-robot', 'badge': 'method-service'},
    'medium': {'label': 'Medium Account', 'icon': 'bi-journal-text', 'badge': 'method-service'},
    'notion': {'label': 'Notion Account', 'icon': 'bi-file-earmark-text', 'badge': 'method-service'},
    'figma': {'label': 'Figma Account', 'icon': 'bi-palette', 'badge': 'method-service'},
}

OAUTH_METHOD_KEYS = {'google', 'apple', 'github', 'microsoft', 'cursor', 'openai', 'medium', 'notion', 'figma'}


def get_login_method_info(method_key, custom_label=''):
    """Return display metadata for an account login method."""
    key = (method_key or '').strip()
    custom = (custom_label or '').strip()
    if not key and not custom:
        return None
    if key == 'other':
        return {
            'key': 'other',
            'label': custom or _('Другой способ'),
            'icon': 'bi-sliders',
            'badge': 'method-other',
            'is_custom': bool(custom),
        }
    if key in LOGIN_METHOD_CATALOG:
        entry = LOGIN_METHOD_CATALOG[key]
        return {
            'key': key,
            'label': _(entry['label']),
            'icon': entry['icon'],
            'badge': entry['badge'],
            'is_custom': False,
        }
    if key in LEGACY_OAUTH_CATALOG:
        entry = LEGACY_OAUTH_CATALOG[key]
        return {
            'key': key,
            'label': entry['label'],
            'icon': entry['icon'],
            'badge': entry['badge'],
            'is_custom': False,
        }
    return {
        'key': key or 'other',
        'label': custom or key,
        'icon': 'bi-box-arrow-in-right',
        'badge': 'method-other',
        'is_custom': True,
    }


def _extract_account_view(raw_cred, source, is_primary=False, fallback_method=''):
    """Build a display-ready account dictionary without mutating persisted data."""
    cred = raw_cred if isinstance(raw_cred, dict) else {}
    username = cred.get('username_decrypted')
    if username is None:
        username = decrypt_data(cred.get('username', ''))
    password = cred.get('password_decrypted')
    if password is None:
        password = decrypt_data(cred.get('password', ''))
    additional_info = cred.get('additional_info_decrypted')
    if additional_info is None:
        additional_info = decrypt_data(cred.get('additional_info', ''))

    label = (cred.get('label') or '').strip()
    login_method = (cred.get('login_method') or '').strip()
    if not login_method and fallback_method:
        login_method = fallback_method.strip()
    login_method_custom = (cred.get('login_method_custom') or '').strip()
    has_password = bool(password or cred.get('password'))

    return {
        'source': source,
        'is_primary': is_primary,
        'label': label,
        'login_method': login_method,
        'login_method_custom': login_method_custom,
        'method_info': get_login_method_info(login_method, login_method_custom),
        'username': username or '',
        'password': password or '',
        'has_password': has_password,
        'additional_info': additional_info or '',
    }


def get_service_accounts(service):
    """Return a unified, backward-compatible list of accounts for a service."""
    accounts = []
    if not isinstance(service, dict):
        return accounts

    primary_raw = service.get('credentials') if isinstance(service.get('credentials'), dict) else {}
    fallback_method = service.get('preferred_oauth_method') or ''
    primary = _extract_account_view(primary_raw, source='primary', is_primary=True, fallback_method=fallback_method)
    if any([
        primary['label'], primary['login_method'], primary['login_method_custom'],
        primary['username'], primary['has_password'], primary['additional_info']
    ]):
        accounts.append(primary)

    extras = service.get('credentials_list')
    if isinstance(extras, list):
        for idx, extra in enumerate(extras):
            if not isinstance(extra, dict):
                continue
            item = _extract_account_view(extra, source=f'extra:{idx}', is_primary=False)
            if any([
                item['label'], item['login_method'], item['login_method_custom'],
                item['username'], item['has_password'], item['additional_info']
            ]):
                accounts.append(item)

    if accounts and not any(acc['is_primary'] for acc in accounts):
        accounts[0]['is_primary'] = True
    return accounts


def collect_service_accounts(form, existing_service=None):
    """Collect unified account rows into (primary_credentials, credentials_list, preferred_oauth_method)."""
    sources = form.getlist('account_source[]')
    labels = form.getlist('account_label[]')
    methods = form.getlist('account_login_method[]')
    custom_methods = form.getlist('account_login_method_custom[]')
    usernames = form.getlist('account_username[]')
    passwords = form.getlist('account_password[]')
    clear_passwords = form.getlist('account_clear_password[]')
    additional_infos = form.getlist('account_additional_info[]')

    try:
        primary_index = int(form.get('account_primary_index', '0'))
    except (TypeError, ValueError):
        primary_index = 0

    existing_primary = {}
    existing_extras = []
    if isinstance(existing_service, dict):
        if isinstance(existing_service.get('credentials'), dict):
            existing_primary = existing_service['credentials']
        if isinstance(existing_service.get('credentials_list'), list):
            existing_extras = existing_service['credentials_list']

    collected = []
    chosen_primary_pos = None

    for i, source in enumerate(sources):
        previous = {}
        if source == 'primary':
            previous = existing_primary
        elif source.startswith('extra:'):
            idx_str = source.split(':', 1)[1]
            if idx_str.isdigit() and int(idx_str) < len(existing_extras):
                candidate = existing_extras[int(idx_str)]
                if isinstance(candidate, dict):
                    previous = candidate

        label = (labels[i] if i < len(labels) else '').strip()
        login_method = (methods[i] if i < len(methods) else '').strip()
        login_method_custom = (custom_methods[i] if i < len(custom_methods) else '').strip()
        if login_method != 'other':
            login_method_custom = ''
        username = (usernames[i] if i < len(usernames) else '').strip()
        password = passwords[i] if i < len(passwords) else ''
        clear_pw = (clear_passwords[i] if i < len(clear_passwords) else '0') == '1'
        additional_info = additional_infos[i] if i < len(additional_infos) else ''

        if password:
            encrypted_password = encrypt_data(password)
        elif clear_pw:
            encrypted_password = ''
        else:
            encrypted_password = previous.get('password', '')

        if not any([label, login_method, login_method_custom, username, encrypted_password, additional_info.strip()]):
            continue

        record = {key: value for key, value in previous.items() if not key.endswith('_decrypted')}
        record['label'] = label
        record['login_method'] = login_method
        record['login_method_custom'] = login_method_custom
        record['username'] = encrypt_data(username)
        record['password'] = encrypted_password
        record['additional_info'] = encrypt_data(additional_info)

        if i == primary_index:
            chosen_primary_pos = len(collected)
        collected.append(record)

    if not collected:
        empty_primary = {
            'label': '',
            'login_method': '',
            'login_method_custom': '',
            'username': '',
            'password': '',
            'additional_info': '',
        }
        return empty_primary, [], ''

    if chosen_primary_pos is None:
        chosen_primary_pos = 0

    primary_credentials = collected[chosen_primary_pos]
    credentials_list = [item for idx, item in enumerate(collected) if idx != chosen_primary_pos]
    primary_method = primary_credentials.get('login_method', '')
    preferred_oauth = primary_method if primary_method in OAUTH_METHOD_KEYS else ''
    return primary_credentials, credentials_list, preferred_oauth


@app.context_processor
def inject_account_helpers():
    return {
        'get_service_accounts': get_service_accounts,
        'get_login_method_info': get_login_method_info,
        'login_method_options': LOGIN_METHOD_CATALOG,
        'legacy_oauth_methods': LEGACY_OAUTH_CATALOG,
    }


def collect_extra_credentials(form, existing=()):
    """Encrypt submitted accounts, retaining an unchanged password by original index."""
    usernames = form.getlist('extra_username[]')
    passwords = form.getlist('extra_password[]')
    indices = form.getlist('extra_index[]')
    result = []
    for i, username in enumerate(usernames):
        password = passwords[i] if i < len(passwords) else ''
        index = indices[i] if i < len(indices) else ''
        previous = existing[int(index)] if index.isdigit() and int(index) < len(existing) else {}
        if not username and not password and not previous:
            continue
        credential = {key: value for key, value in previous.items() if not key.endswith('_decrypted')}
        credential['username'] = encrypt_data(username)
        credential['password'] = encrypt_data(password) if password else previous.get('password', '')
        result.append(credential)
    return result


def encrypt_data(data):
    if not data:
        return ""
    return fernet.encrypt(data.encode()).decode()

def decrypt_data(encrypted_data):
    """
    Расшифровывает данные, зашифрованные с помощью Fernet.
    Автоматически определяет формат данных и обрабатывает их соответственно.
    """
    # Проверяем на пустые данные в начале
    if not encrypted_data or encrypted_data == "" or encrypted_data is None:
        return ""
    
    # Конвертируем в строку если нужно
    if not isinstance(encrypted_data, str):
        encrypted_data = str(encrypted_data)
    
    # Дополнительная проверка на пустую строку после конвертации
    if encrypted_data.strip() == "":
        return ""
    
    # Если данные начинаются с gAAAAA или выглядят как зашифрованные Fernet данные
    if encrypted_data.startswith('gAAAAA') or (len(encrypted_data) > 50 and not ' ' in encrypted_data):
        try:
            return fernet.decrypt(encrypted_data.encode()).decode()
        except Exception:
            # Если расшифровка не удалась, возвращаем предупреждение
            return "⚠️ Данные зашифрованы старым ключом"
    
    # Если данные выглядят как обычный читаемый текст
    if all(ord(c) < 128 and (c.isprintable() or c.isspace()) for c in encrypted_data) and len(encrypted_data) < 100:
        return encrypted_data
    
    # Для всех остальных случаев (длинные строки без пробелов, подозрительные данные)
    try:
        import base64
        # Пытаемся декодировать как base64
        decoded = base64.b64decode(encrypted_data)
        
        # Если успешно декодировалось и выглядит как Fernet данные, пытаемся расшифровать
        if len(decoded) >= 57:
            try:
                return fernet.decrypt(encrypted_data.encode()).decode()
            except Exception:
                return "⚠️ Данные зашифрованы старым ключом"
        else:
            return encrypted_data
    except Exception:
        # Если это явно не текст и не удалось обработать - скорее всего зашифрованные данные
        return "⚠️ Данные зашифрованы старым ключом"
def save_app_config():
    """Сохраняет текущую JSON-совместимую конфигурацию в файл."""
    # Сначала читаем текущий файл, чтобы не потерять ключи, которых нет в app.config
    config_path = os.path.join(APP_DATA_DIR, 'config.json')
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config_to_save = json.load(f)
            if not isinstance(config_to_save, dict):
                config_to_save = {}
    except (FileNotFoundError, json.JSONDecodeError):
        config_to_save = {}

    # Обновляем ключи из app.config, которые должны быть в JSON
    for key in ['version', 'developer', 'service_urls', 'app_info']:
        if key in app.config:
            config_to_save[key] = app.config[key]
            
    # Особо обрабатываем active_data_file
    if app.config.get('active_data_file'):
        config_to_save['active_data_file'] = app.config['active_data_file']
    else:
        # Удаляем ключ, если он None или пустая строка
        config_to_save.pop('active_data_file', None)
        
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(config_to_save, f, ensure_ascii=False, indent=2)

def get_active_data_path():
    """Возвращает полный путь к активному файлу данных из конфигурации."""
    path = app.config.get('active_data_file')
    if path:
        local_candidate = os.path.join(APP_DATA_DIR, 'data', str(path).replace('\\', '/').rsplit('/', 1)[-1])
        if not os.path.exists(path) and os.path.isfile(local_candidate):
            return local_candidate
        # Если путь относительный, сделать его абсолютным относительно APP_DATA_DIR
        if not os.path.isabs(path):
            return os.path.join(APP_DATA_DIR, path)
        return path
    return None

def get_export_dir():
    """Возвращает безопасную директорию для экспорта файлов."""
    # Используем папку Downloads пользователя - стандартное место для загрузок
    downloads_dir = os.path.join(os.path.expanduser("~"), "Downloads")
    if os.path.exists(downloads_dir) and os.access(downloads_dir, os.W_OK):
        return downloads_dir
    
    # Если Downloads недоступна, используем APP_DATA_DIR
    return APP_DATA_DIR


def get_day_with_suffix(d):
    return str(d) + ("th" if 4 <= d <= 20 or 24 <= d <= 30 else {1: "st", 2: "nd", 3: "rd"}.get(d % 10, "th"))

def analyze_hosting(ip_info):
    if not ip_info:
        return {"text": "Неизвестно", "quality": "secondary"}
    
    # Расширенный черный список ключевых слов для хостингов, VPN и дата-центров
    bad_keywords = [
        # Общие термины
        'hosting', 'vpn', 'proxy', 'datacenter', 'vps', 'server', 'cloud', 'cdn', 'dedicated',
        
        # Крупные хостинг-провайдеры и облака
        'hetzner', 'ovh', 'digitalocean', 'linode', 'vultr', 'contabo', 'leaseweb', 'scaleway',
        'amazon', 'aws', 'google', 'gcp', 'microsoft', 'azure', 'oracle', 'ionos', 'upcloud',
        'godaddy', 'bluehost', 'hostgator', 'dreamhost', 'liquidweb', 'choopa', 'frantech',
        'datacamp', # Добавлено для вашего случая
        
        # Названия известных VPN-сервисов
        'nord', 'expressvpn', 'cyberghost', 'private internet access', 'pia', 'surfshark',
        'vyprvpn', 'tunnelbear', 'proton'
    ]
    
    org = ip_info.get('org', '').lower()
    for keyword in bad_keywords:
        if keyword in org:
            return {"text": "Хостинг", "quality": "danger"}

    # Исправлена проверка с .get('hosting') на .get('host')
    if ip_info.get('hosting', {}).get('host'):
         return {"text": "Хостинг", "quality": "danger"}

    return {"text": "ISP/Residential", "quality": "success"}

def load_ai_services():
    """Загружает и расшифровывает серверы из активного зашифрованного файла."""
    active_file = get_active_data_path()
    if not active_file or not os.path.exists(active_file):
        return []

    try:
        # Under the save lock: on Windows an open reader would block os.replace() in save.
        with _SAVE_LOCK:
            with open(active_file, 'rb') as f:
                encrypted_data = f.read()

        if not encrypted_data:
            return []

        decrypted_data = fernet.decrypt(encrypted_data)
        servers = json.loads(decrypted_data.decode('utf-8'))
        
        # Расшифровываем конфиденциальные данные для отображения
        for server in servers:
            # Для обратной совместимости добавляем недостающие ключи
            if 'status' not in server:
                server['status'] = 'active'  # Статус по умолчанию
            if 'payment_info' not in server:
                server['payment_info'] = {}
            if 'payment_period' not in server['payment_info']:
                server['payment_info']['payment_period'] = ''
            if 'panel_credentials' not in server:
                server['panel_credentials'] = {}
            if 'hoster_credentials' not in server:
                server['hoster_credentials'] = {}
            if 'login_method' not in server.get('hoster_credentials', {}):
                server['hoster_credentials']['login_method'] = 'password'
            if 'geolocation' not in server:
                server['geolocation'] = {}
            if 'checks' not in server:
                server['checks'] = {"dns_ok": False, "streaming_ok": False}

            if "ssh_credentials" in server:
                if 'root_password' not in server['ssh_credentials']:
                    server['ssh_credentials']['root_password'] = ''
                if 'root_login_allowed' not in server['ssh_credentials']:
                    server['ssh_credentials']['root_login_allowed'] = False
                server["ssh_credentials"]["password_decrypted"] = decrypt_data(server["ssh_credentials"].get("password", ""))
                server["ssh_credentials"]["root_password_decrypted"] = decrypt_data(server["ssh_credentials"].get("root_password", ""))
            
            # Анализ хостинга
            server['hosting_analysis'] = analyze_hosting(server.get('geolocation'))

            # Форматируем дату
            due_date_str = server.get('payment_info', {}).get('next_due_date')
            if due_date_str:
                try:
                    date_obj = datetime.strptime(due_date_str, '%Y-%m-%d').date()
                    day_with_suffix = get_day_with_suffix(date_obj.day)
                    server['payment_info']['formatted_date'] = date_obj.strftime(f'%B {day_with_suffix}, %Y')
                except (ValueError, TypeError):
                    server['payment_info']['formatted_date'] = due_date_str
            else:
                server['payment_info']['formatted_date'] = 'N/A'


            if "ssh_credentials" in server and "password" in server["ssh_credentials"]:
                pass # Логика перенесена выше для согласованности
            
            # Расшифровываем данные панели управления
            if "panel_credentials" in server:
                server["panel_credentials"]["user_decrypted"] = decrypt_data(server["panel_credentials"].get("user", ""))
                server["panel_credentials"]["password_decrypted"] = decrypt_data(server["panel_credentials"].get("password", ""))

            # Расшифровываем данные кабинета хостера
            if "hoster_credentials" in server:
                server["hoster_credentials"]["user_decrypted"] = decrypt_data(server["hoster_credentials"].get("user", ""))
                server["hoster_credentials"]["password_decrypted"] = decrypt_data(server["hoster_credentials"].get("password", ""))

            # Расшифровываем основные учетные данные (credentials)
            if "credentials" in server:
                server["credentials"]["username_decrypted"] = decrypt_data(server["credentials"].get("username", ""))
                server["credentials"]["password_decrypted"] = decrypt_data(server["credentials"].get("password", ""))
                server["credentials"]["additional_info_decrypted"] = decrypt_data(server["credentials"].get("additional_info", ""))

            # Расшифровываем дополнительные учетные данные (credentials_list)
            if "credentials_list" in server and isinstance(server["credentials_list"], list):
                for cred in server["credentials_list"]:
                    try:
                        if isinstance(cred, dict):
                            cred["username_decrypted"] = decrypt_data(cred.get("username", ""))
                            cred["password_decrypted"] = decrypt_data(cred.get("password", ""))
                            cred["additional_info_decrypted"] = decrypt_data(cred.get("additional_info", ""))
                    except Exception:
                        continue

            if 'receipts' in server.get('payment_info', {}):
                # Сортировка чеков по дате загрузки (от новых к старым)
                server['payment_info']['receipts'].sort(key=lambda r: r.get('upload_date', ''), reverse=True)

        return servers
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    except (InvalidToken, Exception):
        # Если ключ неверный или файл поврежден
        flash(_('Не удалось расшифровать файл данных. Проверьте ваш SECRET_KEY или целостность файла.'), 'danger')
        return []

_SAVE_LOCK = threading.RLock()


@app.before_request
def _serialize_data_changes():
    """Run state-changing requests one at a time so load-modify-save cannot lose updates."""
    from flask import g
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        _SAVE_LOCK.acquire()
        g._holds_save_lock = True


@app.teardown_request
def _release_data_lock(_exc=None):
    from flask import g
    if g.pop('_holds_save_lock', False):
        _SAVE_LOCK.release()


def save_ai_services(servers):
    """Шифрует и сохраняет полный список серверов в активный файл."""
    active_file = get_active_data_path()
    if not active_file:
        flash(_('Ошибка: не указан активный файл данных. Сохранение невозможно.'), 'danger')
        return False

    # Создаем копию для безопасного сохранения, удаляя временные поля
    servers_to_save = copy.deepcopy(servers)
    for server in servers_to_save:
        # Удаляем все временные расшифрованные ключи
        if 'ssh_credentials' in server:
            server['ssh_credentials'].pop('password_decrypted', None)
            server['ssh_credentials'].pop('root_password_decrypted', None)
        if 'panel_credentials' in server:
            server['panel_credentials'].pop('user_decrypted', None)
            server['panel_credentials'].pop('password_decrypted', None)
        if 'hoster_credentials' in server:
            server['hoster_credentials'].pop('user_decrypted', None)
            server['hoster_credentials'].pop('password_decrypted', None)
        if 'credentials' in server:
            server['credentials'].pop('username_decrypted', None)
            server['credentials'].pop('password_decrypted', None)
            server['credentials'].pop('additional_info_decrypted', None)
        # Удаляем расшифрованные поля из дополнительных учетных данных
        if 'credentials_list' in server and isinstance(server['credentials_list'], list):
            for cred in server['credentials_list']:
                if isinstance(cred, dict):
                    cred.pop('username_decrypted', None)
                    cred.pop('password_decrypted', None)
                    cred.pop('additional_info_decrypted', None)
        
        # Удаляем другие временные поля, созданные для UI
        server.pop('hosting_analysis', None)
        server.pop('os_icon', None)
        server.pop('masked_panel_url', None)
        if 'payment_info' in server:
            server['payment_info'].pop('formatted_date', None)

    with _SAVE_LOCK:
        # Never replace a database that the current key cannot read: it may hold
        # data under another key or be damaged, and overwriting it loses it for good.
        try:
            with open(active_file, 'rb') as f:
                existing = f.read()
        except FileNotFoundError:
            existing = b''
        if existing:
            try:
                fernet.decrypt(existing)
            except Exception:
                flash(_('Сохранение отменено: текущий файл данных не расшифровывается этим ключом или повреждён. Файл оставлен без изменений.'), 'danger')
                return False

        try:
            json_string = json.dumps(servers_to_save, ensure_ascii=False, indent=2)
            encrypted_data = fernet.encrypt(json_string.encode('utf-8'))
            if existing:
                with open(active_file + '.bak', 'wb') as f:
                    f.write(existing)
            # Atomic replace: readers see either the old or the new file, never half of it.
            tmp_path = f"{active_file}.tmp-{os.getpid()}-{threading.get_ident()}"
            with open(tmp_path, 'wb') as f:
                f.write(encrypted_data)
                f.flush()
                os.fsync(f.fileno())
            # Windows: antivirus or backup tools may hold the file briefly.
            for attempt in range(10):
                try:
                    os.replace(tmp_path, active_file)
                    break
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(0.1)
            return True
        except Exception as e:
            try:
                if 'tmp_path' in locals() and os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            flash(_('Произошла ошибка при сохранении файла: %(value1)s', value1=str(e)), 'danger')
            return False


def re_encrypt_service_data(service, external_fernet, current_fernet):
    """
    Перешифровывает зашифрованные поля сервиса с внешнего ключа на текущий ключ.
    Принимает сервис, внешний fernet объект и текущий fernet объект.
    Возвращает сервис с перешифрованными данными.
    """
    service_copy = copy.deepcopy(service)
    
    # Список полей для перешифровки
    fields_to_reencrypt = [
        ('credentials', 'username'),
        ('credentials', 'password'),
        ('credentials', 'additional_info'),
        ('personal_cabinet', 'account_email'),
        ('ssh_credentials', 'password'),
        ('ssh_credentials', 'root_password'),
        ('panel_credentials', 'user'),
        ('panel_credentials', 'password'),
        ('hoster_credentials', 'user'),
        ('hoster_credentials', 'password')
    ]
    
    for section, field in fields_to_reencrypt:
        try:
            # Проверяем, существует ли секция и поле
            if section in service_copy and field in service_copy[section]:
                encrypted_value = service_copy[section][field]
                
                # Пропускаем пустые значения
                if not encrypted_value or encrypted_value == "":
                    continue
                
                # Расшифровываем внешним ключом
                try:
                    decrypted_value = external_fernet.decrypt(encrypted_value.encode()).decode()
                    # Зашифровываем текущим ключом
                    reencrypted_value = current_fernet.encrypt(decrypted_value.encode()).decode()
                    service_copy[section][field] = reencrypted_value
                except Exception as e:
                    # Если не удалось расшифровать внешним ключом, возможно это уже текущий ключ
                    # или пустые данные - оставляем как есть
                    continue
                    
        except Exception as e:
            # В случае ошибки с секцией, продолжаем обработку других полей
            continue
    
    # Обрабатываем список дополнительных учетных данных
    try:
        if 'credentials_list' in service_copy and isinstance(service_copy['credentials_list'], list):
            new_list = []
            for cred in service_copy['credentials_list']:
                if not isinstance(cred, dict):
                    continue
                new_cred = dict(cred)
                for key in ['username', 'password', 'additional_info']:
                    try:
                        value = cred.get(key)
                        if value:
                            # Пытаемся расшифровать внешним ключом и зашифровать текущим
                            decrypted = external_fernet.decrypt(value.encode()).decode()
                            new_cred[key] = current_fernet.encrypt(decrypted.encode()).decode()
                    except Exception:
                        # Если не удалось — оставляем как есть (возможно уже текущий ключ)
                        pass
                # Убираем временные расшифрованные ключи, если были
                new_cred.pop('username_decrypted', None)
                new_cred.pop('password_decrypted', None)
                new_cred.pop('additional_info_decrypted', None)
                new_list.append(new_cred)
            service_copy['credentials_list'] = new_list
    except Exception:
        pass

    return service_copy


def migrate_data():
    """
    Выполняет однократную миграцию из старого формата `servers.json`
    в новый зашифрованный `servers.json.enc`.
    Также мигрирует из локальных файлов в директорию данных приложения.
    """
    # Путь к файлам в старой директории проекта
    old_json_path = 'data/servers.json'
    old_enc_path = 'data/servers.json.enc'
    
    # Путь к файлу в новой директории данных
    new_enc_path = os.path.join(APP_DATA_DIR, 'data', 'servers.json.enc')
    
    # Сначала проверяем, нужно ли мигрировать из старого json в новый enc
    if os.path.exists(old_json_path) and not os.path.exists(old_enc_path) and not os.path.exists(new_enc_path):
        print("Обнаружен старый файл данных. Выполняется миграция...")
        try:
            # Загружаем старые данные
            with open(old_json_path, 'r', encoding='utf-8') as f:
                servers = json.load(f)
            
            # Сохраняем их в новом зашифрованном формате в новой директории
            json_string = json.dumps(servers, ensure_ascii=False, indent=2)
            encrypted_data = fernet.encrypt(json_string.encode('utf-8'))
            with open(new_enc_path, 'wb') as f:
                f.write(encrypted_data)

            # Обновляем config.json, чтобы использовать новый файл по умолчанию
            app.config['active_data_file'] = os.path.join('data', 'ai_services.json.enc')
            save_app_config()
            
            # Переименовываем старый файл, чтобы избежать повторной миграции
            os.rename(old_json_path, old_json_path + '.bak')
            print(f"Миграция успешно завершена. Данные сохранены в {new_enc_path}.")
            print(f"Старый файл переименован в {old_json_path}.bak.")
        except Exception as e:
            print(f"Ошибка миграции данных: {e}")
    
    # Затем проверяем, нужно ли мигрировать из старого зашифрованного формата в новую директорию
    elif os.path.exists(old_enc_path) and not os.path.exists(new_enc_path):
        print("Выполняется миграция шифрованного файла в новую директорию...")
        try:
            # Копируем файл в новую директорию
            os.makedirs(os.path.dirname(new_enc_path), exist_ok=True)
            with open(old_enc_path, 'rb') as src, open(new_enc_path, 'wb') as dst:
                dst.write(src.read())
            
            # Обновляем config.json, чтобы использовать новый файл по умолчанию
            app.config['active_data_file'] = os.path.join('data', 'ai_services.json.enc')
            save_app_config()
            
            print(f"Миграция файла в новую директорию завершена успешно.")
        except Exception as e:
            print(f"Ошибка миграции файла: {e}")
    
    # Если файл данных не прикреплен или не существует, создаем его
    active_file = get_active_data_path()
    if not active_file or not os.path.exists(active_file):
        print("Активный файл данных не прикреплен или не существует. Создание файла по умолчанию...")
        default_path = os.path.join('data', 'ai_services.json.enc')
        full_path = os.path.join(APP_DATA_DIR, default_path)
        
        # Создаем пустой файл, если он не существует
        if not os.path.exists(full_path):
            try:
                json_string = json.dumps([], ensure_ascii=False, indent=2)
                encrypted_data = fernet.encrypt(json_string.encode('utf-8'))
                os.makedirs(os.path.dirname(full_path), exist_ok=True)
                with open(full_path, 'wb') as f:
                    f.write(encrypted_data)
                    
                # Обновляем config.json, чтобы использовать новый файл по умолчанию
                app.config['active_data_file'] = default_path
                save_app_config()
                
                print(f"Создан новый файл данных: {full_path}")
            except Exception as e:
                print(f"Ошибка создания файла данных: {e}")

# Выполняем проверку и миграцию при старте приложения
migrate_data()
migrate_data()

# OAuth функции для выбора предпочитаемого метода входа
@app.template_filter('encrypt_warning')
def encrypt_warning_filter(text):
    """
    Фильтр для выделения предупреждений о зашифрованных данных
    """
    if isinstance(text, str) and "⚠️ Данные зашифрованы старым ключом" in text:
        return f'<span class="encrypted-data-warning">{text}</span>'
    return text

@app.after_request
def add_security_headers(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response

@app.errorhandler(500)
def internal_error(error):
    """Обработчик внутренних ошибок сервера."""
    print(f"❌ Internal Server Error: {error}")
    import traceback
    traceback.print_exc()
    return render_template('error.html', error=error), 500

@app.route('/')
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def index():
    services = load_ai_services()
    types = catalog.known_types({}, services)
    return render_template('index.html', servers=services,
                           filter_types=sorted(types, key=lambda t: type_label(t).casefold()),
                           filter_features=catalog.known_features(services))

@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

def type_label(value):
    """Translated name of a built-in type; user-defined types stay as typed."""
    return _(catalog.TYPE_LABELS[value]) if value in catalog.TYPE_LABELS else (value or '')


@app.context_processor
def inject_catalog_helpers():
    return {
        'type_label': type_label,
        'status_labels': catalog.STATUS_LABELS,
        'cycle_labels': catalog.CYCLE_LABELS,
        'format_money': catalog.format_money,
        'yearly_cost': catalog.yearly_cost,
        'payment_state': catalog.payment_state,
        'feature_list': catalog.feature_list,
        'decrypt_data': decrypt_data,
    }


def load_schema():
    """Form options from ai_services_schema.json, or the built-in defaults."""
    base = sys._MEIPASS if getattr(sys, 'frozen', False) else '.'
    try:
        with open(os.path.join(base, 'ai_services_schema.json'), 'r', encoding='utf-8') as f:
            return {**catalog.DEFAULT_SCHEMA, **json.load(f)}
    except (OSError, ValueError) as e:
        print(f"⚠️ Ошибка загрузки схемы, используется встроенная: {e}")
        return catalog.DEFAULT_SCHEMA


def find_service(services, service_id):
    return next((s for s in services if str(s.get('id')) == str(service_id)), None)


def pending_error(default):
    """Reasons that load/save reported through flash(), as one text for a JSON answer."""
    return ' '.join(dict.fromkeys(get_flashed_messages())) or default


def remove_upload(filename):
    if filename:
        try:
            os.remove(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        except OSError as e:
            print(f"Не удалось удалить файл {filename}: {e}")


def apply_service_form(service, form, others):
    """Copy the submitted editor form into ``service``. Returns an error text or None."""
    name = (form.get('name') or '').strip()
    if not name:
        return _('Укажите название сервиса.')
    try:
        cost = float((form.get('cost_monthly') or '0').replace(',', '.'))
    except ValueError:
        cost = -1
    if not 0 <= cost < 1e9:
        return _('Стоимость должна быть числом не меньше нуля.')
    next_payment = (form.get('next_payment_date') or '').strip()
    if next_payment and not catalog.parse_date(next_payment):
        return _('Проверьте дату следующего платежа.')

    if 'account_form_mode' in form or 'account_source[]' in form:
        credentials, credentials_list, preferred_oauth = collect_service_accounts(form, service)
    else:
        credentials = dict(service.get('credentials') or {})
        credentials['username'] = encrypt_data(form.get('username'))
        if form.get('password'):  # Пустое поле сохраняет прежний пароль
            credentials['password'] = encrypt_data(form.get('password'))
        credentials['additional_info'] = encrypt_data(form.get('additional_info'))
        credentials_list = collect_extra_credentials(form, service.get('credentials_list') or [])
        preferred_oauth = form.get('preferred_oauth_method')

    service_type = form.get('service_type')
    if service_type == '__custom__':
        service_type = form.get('service_type_custom')
    cabinet = service.get('personal_cabinet') if isinstance(service.get('personal_cabinet'), dict) else {}
    color = (form.get('gradient_color') or '').strip()
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
        color = '#667eea'
    # Второй цвет градиента — тот же оттенок, темнее на 30%
    darker = '#' + ''.join(f'{int(int(color[i:i + 2], 16) * 0.7):02x}' for i in (1, 3, 5))

    service.update({
        'name': name,
        'service_type': catalog.canonical(service_type, catalog.known_types(load_schema(), others)),
        'provider': form.get('provider'),
        'login_url': form.get('login_url'),
        'preferred_oauth_method': preferred_oauth,
        'credentials': credentials,
        'credentials_list': credentials_list,
        'subscription': {
            'plan_name': form.get('plan_name'),
            'cost_monthly': cost,
            'currency': form.get('currency'),
            'billing_cycle': form.get('billing_cycle'),
            'next_payment_date': next_payment,
            'auto_renewal': 'auto_renewal' in form,
            'payment_method': form.get('payment_method'),
            'notes': form.get('subscription_notes'),
        },
        'personal_cabinet': {
            **cabinet,
            'dashboard_url': form.get('dashboard_url'),
            'account_email': encrypt_data(form.get('account_email')),
        },
        'features': catalog.normalize_features(form.get('features'), catalog.known_features(others)),
        'status': form.get('status') or 'active',
        'notes': form.get('notes'),
        'updated_at': datetime.now().isoformat(),
        'gradient_color': color,
        'gradient_color1': color,
        'gradient_color2': darker,
        'gradient_css': f'linear-gradient(135deg, {color} 0%, {darker} 100%)',
    })
    return None


def save_service_form(services, service, success_message):
    """Validate, store and answer the editor. Nothing on disk changes unless the save succeeds."""
    others = [s for s in services if s is not service]
    error = apply_service_form(service, request.form, others)
    old_icon = service.get('icon_filename')
    new_icon = None
    if not error:
        upload = request.files.get('icon_filename')
        if upload and upload.filename:
            new_icon = f"{service['id']}_{uuid.uuid4().hex[:8]}_{secure_filename(upload.filename)}"
            upload.save(os.path.join(app.config['UPLOAD_FOLDER'], new_icon))
            service['icon_filename'] = new_icon
        if not save_ai_services(services):
            remove_upload(new_icon)
            # save_ai_services explains the reason through flash()
            error = pending_error(_('Не удалось сохранить изменения.'))

    wants_json = request.accept_mimetypes.best == 'application/json'
    if error:
        if wants_json:
            return jsonify({'success': False, 'error': error}), 400
        flash(error, 'danger')
        return redirect(request.path)
    if new_icon:
        remove_upload(old_icon)
    flash(success_message, 'success')
    target = url_for('index', highlight_id=service['id'])
    return jsonify({'success': True, 'redirect': target}) if wants_json else redirect(target)


def render_service_form(template, services, **context):
    schema = load_schema()
    known = catalog.known_features(services)
    suggestions = {f.casefold(): f for f in catalog.FEATURE_SUGGESTIONS}
    suggestions.update({f.casefold(): f for f in known})
    return render_template(template, schema=schema, service_types=catalog.known_types(schema, services),
                           feature_suggestions=sorted(suggestions.values(), key=str.casefold), **context)


@app.route('/add', methods=['GET', 'POST'])
@yubikey_auth.require_auth if yubikey_auth else lambda f: f
def add_service():
    services = load_ai_services()
    if request.method == 'POST':
        service = {'id': max((s.get('id', 0) for s in services), default=0) + 1,
                   'created_at': datetime.now().isoformat()}
        services.append(service)
        return save_service_form(services, service, _('AI-сервис успешно добавлен!'))
    return render_service_form('add_service.html', services, accounts=[])

@app.route('/delete/<service_id>', methods=['POST'])
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def delete_service(service_id):
    services = load_ai_services()
    service = find_service(services, service_id)
    if service is None:
        flash(_('AI-сервис не найден.'), 'danger')
    elif save_ai_services([s for s in services if s is not service]):
        remove_upload(service.get('icon_filename'))
        flash(_('AI-сервис успешно удален.'), 'success')
    return redirect(url_for('index'))


@app.route('/clear/<service_id>', methods=['POST'])
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def clear_service(service_id):
    """Remove the stored details while keeping the service card itself."""
    services = load_ai_services()
    service = find_service(services, service_id)
    if service is None:
        flash(_('AI-сервис не найден.'), 'danger')
        return redirect(url_for('index'))
    for field in ('credentials', 'credentials_list', 'subscription', 'personal_cabinet', 'features', 'login_url',
                  'notes', 'documentation_url', 'preferred_oauth_method'):
        service.pop(field, None)
    if save_ai_services(services):
        flash(_('Данные сервера очищены. Карточка сервиса сохранена.'), 'success')
        log_security_event('clear_service', f"Очищены данные сервиса {service['id']}")
    return redirect(url_for('index', highlight_id=service['id']))


@app.route('/delete-all-services', methods=['POST'])
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def delete_all_services():
    """Удаляет все AI-сервисы с подтверждением"""
    services = load_ai_services()
    if not services:
        flash(_('Нет сервисов для удаления.'), 'info')
    elif save_ai_services([]):
        for service in services:
            remove_upload(service.get('icon_filename'))
        flash(_('Все AI-сервисы удалены: %(value1)s.', value1=len(services)), 'success')
        log_security_event('delete_all_services', f'Удалено {len(services)} сервисов')
    return redirect(url_for('index'))


@app.route('/edit/<service_id>', methods=['GET', 'POST'])
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def edit_service(service_id):
    services = load_ai_services()
    service = find_service(services, service_id)
    if service is None:
        if request.method == 'POST' and request.accept_mimetypes.best == 'application/json':
            return jsonify({'success': False, 'error': pending_error(_('AI-сервис не найден.'))}), 404
        flash(_('AI-сервис не найден.'), 'danger')
        return redirect(url_for('index'))
    if request.method == 'POST':
        return save_service_form(services, service, _('AI-сервис успешно обновлен!'))

    view = copy.deepcopy(service)
    for field in ('subscription', 'personal_cabinet'):
        if not isinstance(view.get(field), dict):
            view[field] = {}
    view['features'] = catalog.feature_list(view)
    view['personal_cabinet']['account_email'] = decrypt_data(view['personal_cabinet'].get('account_email'))
    return render_service_form('edit_service.html', services, service=view, accounts=get_service_accounts(service))


@app.route('/service/<service_id>/quick', methods=['POST'])
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def quick_update(service_id):
    """Change the status or the next payment date directly on the card."""
    services = load_ai_services()
    service = find_service(services, service_id)
    if service is None:
        return jsonify({'success': False, 'error': pending_error(_('AI-сервис не найден.'))}), 404
    payload = request.get_json(silent=True) or {}
    if 'status' in payload:
        if payload['status'] not in catalog.STATUS_LABELS:
            return jsonify({'success': False, 'error': _('Неизвестный статус.')}), 400
        service['status'] = payload['status']
    elif 'next_payment_date' in payload:
        value = payload['next_payment_date']
        if value and not catalog.parse_date(value):
            return jsonify({'success': False, 'error': _('Проверьте дату следующего платежа.')}), 400
        if not isinstance(service.get('subscription'), dict):
            service['subscription'] = {}
        service['subscription']['next_payment_date'] = value or ''
    else:
        return jsonify({'success': False, 'error': _('Нет изменений для сохранения.')}), 400
    service['updated_at'] = datetime.now().isoformat()
    if not save_ai_services(services):
        error = pending_error(_('Не удалось сохранить изменения.'))
        return jsonify({'success': False, 'error': error}), 500
    return jsonify({'success': True, 'payment_state': catalog.payment_state(service),
                    'updated_at': service['updated_at']})


@app.route('/service/<service_id>/secret', methods=['POST'])
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def reveal_secret(service_id):
    """Return one password or login note on demand, so the list page never contains them."""
    payload = request.get_json(silent=True) or {}
    service = find_service(load_ai_services(), service_id)
    accounts = get_service_accounts(service)
    index, field = payload.get('account'), payload.get('field')
    if type(index) is not int or not 0 <= index < len(accounts) or field not in ('password', 'additional_info'):
        return jsonify({'success': False, 'error': _('Данные не найдены. Обновите страницу.')}), 404
    return jsonify({'success': True, 'value': accounts[index][field]})

@app.route('/service/<service_id>/receipts/add', methods=['POST'])
def add_receipt(service_id):
    services = load_ai_services()
    # Приводим service_id к int для корректного сравнения с данными
    try:
        service_id_int = int(service_id)
    except ValueError:
        return jsonify({'error': 'Неверный ID сервиса'}), 400
    
    service = next((s for s in services if s['id'] == service_id_int), None)
    
    if service is None:
        return jsonify({'error': 'Сервис не найден'}), 404

    if 'receipt_file' not in request.files:
        return jsonify({"error": "Файл чека отсутствует"}), 400
    
    file = request.files['receipt_file']
    description = request.form.get('description', 'Чек')

    if file and file.filename != '' and allowed_file(file.filename):
        original_filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        unique_filename = f"{service_id}_{timestamp}_{original_filename}"
        
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], unique_filename))
        
        if 'payment_info' not in service: service['payment_info'] = {}
        if 'receipts' not in service['payment_info']: service['payment_info']['receipts'] = []
            
        new_receipt = {
            'filename': unique_filename,
            'original_name': original_filename,
            'description': description,
            'upload_date': datetime.now().isoformat()
        }
        service['payment_info']['receipts'].append(new_receipt)
        
        save_ai_services(services)
        
        # Возвращаем добавленный чек с отформатированной датой для UI
        new_receipt['formatted_date'] = datetime.fromisoformat(new_receipt['upload_date']).strftime('%Y-%m-%d %H:%M')
        return jsonify(new_receipt)
    
    return jsonify({"error": "Недопустимый файл"}), 400

@app.route('/service/<service_id>/receipts/delete/<path:filename>', methods=['POST'])
def delete_receipt(service_id, filename):
    services = load_ai_services()
    # Приводим service_id к int для корректного сравнения с данными
    try:
        service_id_int = int(service_id)
    except ValueError:
        return jsonify({'error': 'Неверный ID сервиса'}), 400
    
    service = next((s for s in services if s['id'] == service_id_int), None)
    
    if service is None:
        return jsonify({'error': 'Сервис не найден'}), 404

    receipts = service.get('payment_info', {}).get('receipts', [])
    receipt_to_delete = next((r for r in receipts if r.get('filename') == filename), None)
    
    if not receipt_to_delete:
        return jsonify({"error": "Чек не найден"}), 404

    # Удаляем файл с диска
    try:
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        if os.path.exists(filepath):
            os.remove(filepath)
    except OSError as e:
        print(f"Ошибка удаления файла {filepath}: {e}") # Логгируем, но не останавливаем процесс

    # Удаляем запись из JSON
    service['payment_info']['receipts'].remove(receipt_to_delete)
    save_ai_services(services)
    
    return jsonify({"success": True, "message": "Чек удален"})





@app.route('/help')
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def help_page():
    """Отображает страницу справки с содержимым TERMINAL_HELP.md."""
    return render_template('help.html')

@app.route('/about')
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def about_page():
    app_info = app.config.get('app_info', {})
    return render_template('about.html', app_info=app_info)


@app.route('/settings')
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def settings_page():
    """Отображает страницу управления данными."""
    return render_template('settings.html')

@app.route('/data/export')
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def export_data():
    """Отдает текущий активный файл данных для скачивания."""
    active_file = get_active_data_path()
    if not active_file or not os.path.exists(active_file):
        flash(_('Нет активного файла данных для экспорта.'), 'warning')
        return redirect('/settings')
    
    # Для PyWebView создаем копию файла в папке Downloads для удобного доступа
    try:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        export_filename = f"ai_services_export_{timestamp}.enc"
        export_dir = get_export_dir()
        export_path = os.path.join(export_dir, export_filename)
        
        # Копируем файл в папку Downloads
        import shutil
        shutil.copy2(active_file, export_path)
        
        flash(_('✅ Файл данных экспортирован как: %(value1)s в папку Downloads', value1=export_filename), 'success')
        
        return send_from_directory(
                export_dir, 
            export_filename, 
        as_attachment=True
    )
    except Exception as e:
        flash(_('Ошибка при экспорте: %(value1)s', value1=str(e)), 'danger')
        return redirect('/settings')

@app.route('/data/export_key')
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def export_key():
    """Экспортирует SECRET_KEY в виде .env файла для скачивания."""
    try:
        # Создаем .env файл в папке Downloads
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        key_filename = f"SECRET_KEY_{timestamp}.env"
        export_dir = get_export_dir()
        key_path = os.path.join(export_dir, key_filename)
        
        with open(key_path, 'w', encoding='utf-8') as f:
            f.write(f"SECRET_KEY={SECRET_KEY}\n")
            f.write(f"FLASK_SECRET_KEY={os.urandom(32).hex()}\n")
        
        flash(_('✅ Ключ шифрования экспортирован как: %(value1)s в папку Downloads', value1=key_filename), 'success')
        
        return send_from_directory(
            export_dir,
            key_filename,
            as_attachment=True
        )
    except Exception as e:
        flash(_('Ошибка при экспорте ключа: %(value1)s', value1=str(e)), 'danger')
        return redirect('/settings')

@app.route('/data/export_package')
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def export_package():
    """Создает ZIP архив с данными, ключом и загруженными файлами."""
    try:
        import zipfile
        
        # Проверяем наличие активного файла данных
        active_file = get_active_data_path()
        if not active_file or not os.path.exists(active_file):
            flash(_('Нет активного файла данных для экспорта.'), 'warning')
            return redirect('/settings')
        
        # Создаем ZIP файл в папке Downloads
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_filename = f'ai_services_backup_{timestamp}.zip'
        export_dir = get_export_dir()
        zip_path = os.path.join(export_dir, zip_filename)
        
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            # Добавляем файл данных сервера
            zipf.write(active_file, f"servers_{timestamp}.enc")
            
            # Создаем и добавляем файл с ключом
            env_content = f"SECRET_KEY={SECRET_KEY}\nFLASK_SECRET_KEY={os.urandom(32).hex()}\n"
            zipf.writestr("SECRET_KEY.env", env_content)
            
            # Добавляем загруженные файлы (если они есть)
            uploads_dir = os.path.join(get_app_data_dir(), "uploads")
            if os.path.exists(uploads_dir):
                for filename in os.listdir(uploads_dir):
                    file_path = os.path.join(uploads_dir, filename)
                    if os.path.isfile(file_path):
                        zipf.write(file_path, f"uploads/{filename}")
            
            # Добавляем README с инструкциями
            readme_content = f"""AI Manager - Экспорт данных
===========================================

Дата экспорта: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}

Содержимое архива:
- servers_{timestamp}.enc - Зашифрованные данные AI-сервисов
- SECRET_KEY.env - Ключ шифрования (поместите в папку с приложением)
- uploads/ - Загруженные файлы (иконки, документы и т.д.)

Инструкция по импорту:
1. Скопируйте SECRET_KEY.env в папку с новой установкой AI Manager
2. Переименуйте SECRET_KEY.env в .env
3. Перезапустите приложение
4. В разделе "Настройки" -> "Управление данными" импортируйте файл servers_{timestamp}.enc
5. Скопируйте содержимое папки uploads/ в папку uploads/ новой установки

ВАЖНО: Храните этот архив в безопасном месте. Любой, кто имеет доступ к нему,
может расшифровать ваши данные о AI-сервисах!
"""
            zipf.writestr("README.txt", readme_content)
        
        flash(_('✅ Полный архив создан как: %(value1)s в папке Downloads', value1=zip_filename), 'success')
        
        # Отправляем ZIP файл
        return send_from_directory(
            export_dir,
            zip_filename,
            as_attachment=True
        )
        
    except Exception as e:
        flash(_('Ошибка при создании архива: %(value1)s', value1=str(e)), 'danger')
        return redirect('/settings')

@app.route('/data/import', methods=['POST'])
def import_data():
    global app_config
    try:
        uploaded_file = request.files['data_file']
        if uploaded_file and allowed_file(uploaded_file.filename) and uploaded_file.filename.endswith('.enc'):
            # Создаем уникальное имя файла с временной меткой
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"imported_{timestamp}_{secure_filename(uploaded_file.filename)}"
            
            # Получаем директорию для хранения данных
            app_data_dir = get_app_data_dir()
            data_dir = os.path.join(app_data_dir, "data")
            
            # Убедимся, что директория существует
            os.makedirs(data_dir, exist_ok=True)
            
            file_path = os.path.join(data_dir, filename)
            uploaded_file.save(file_path)
            
            # Проверяем, что файл действительно зашифрован и может быть прочитан с нашим ключом
            try:
                with open(file_path, 'rb') as f:
                    encrypted_data = f.read()
                
                # Расшифровываем файл с текущим ключом
                decrypted_data = fernet.decrypt(encrypted_data)
                servers_data = json.loads(decrypted_data.decode('utf-8'))
                
                # КРИТИЧЕСКИ ВАЖНО: Если файл уже зашифрован текущим ключом,
                # но содержит поля, зашифрованные другим ключом - перешифровываем их
                # (это может случиться при смене ключа и последующем импорте)
                reencrypted_servers_data = []
                for server in servers_data:
                    # Пытаемся перешифровать каждый сервис (если нужно)
                    # Используем тот же ключ для external и current - если поля уже
                    # зашифрованы текущим ключом, функция их не изменит
                    reencrypted_server = re_encrypt_service_data(server, fernet, fernet)
                    reencrypted_servers_data.append(reencrypted_server)
                
                # Сохраняем перешифрованные данные обратно в файл
                json_string = json.dumps(reencrypted_servers_data, ensure_ascii=False, indent=2)
                encrypted_data = fernet.encrypt(json_string.encode('utf-8'))
                with open(file_path, 'wb') as f:
                    f.write(encrypted_data)
                
                flash(_('Файл данных успешно импортирован и прикреплен!'), 'success')
            except (InvalidToken, json.JSONDecodeError, Exception) as e:
                # Удаляем файл, если он не может быть расшифрован
                os.remove(file_path)
                flash(_('Ошибка: файл не может быть расшифрован или поврежден. Возможно, он создан с другим ключом.'), 'danger')
                return redirect('/settings')
            
            # Обновляем конфигурацию для использования нового файла
            app.config['active_data_file'] = file_path
            save_app_config()
            return redirect('/settings')
        else:
            flash(_('Неверный тип файла. Пожалуйста, выберите файл .enc'), 'danger')
    except Exception as e:
        flash(_('Ошибка при импорте файла: %(value1)s', value1=str(e)), 'danger')
    return redirect('/settings')

@app.route('/data/import_external', methods=['POST'])
def import_external_data():
    global app_config
    try:
        uploaded_file = request.files['external_file']
        external_key = request.form.get('external_key', '').strip()
        
        if not uploaded_file or not external_key:
            flash(_('Необходимо выбрать файл и указать внешний ключ шифрования.'), 'danger')
            return redirect('/settings')
            
        if not uploaded_file.filename.endswith('.enc'):
            flash(_('Неверный тип файла. Пожалуйста, выберите файл .enc'), 'danger')
            return redirect('/settings')
        
        # Проверяем формат ключа (должен быть в формате Fernet)
        try:
            # Попытаемся создать экземпляр Fernet с предоставленным ключом
            # Это лучше, чем проверка префикса, так как ключи могут иметь разные префиксы
            test_fernet = Fernet(external_key.encode())
        except Exception:
            flash(_('Неверный формат ключа шифрования. Ключ должен быть действительным ключом Fernet.'), 'danger')
            return redirect('/settings')
        
        # Создаем временный файл для проверки
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False) as temp_file:
            uploaded_file.save(temp_file.name)
            temp_file_path = temp_file.name
        
        try:
            # Пытаемся расшифровать файл с внешним ключом
            fernet_external = Fernet(external_key.encode())
            with open(temp_file_path, 'rb') as f:
                encrypted_data = f.read()
            
            decrypted_data = fernet_external.decrypt(encrypted_data)
            servers_data = json.loads(decrypted_data.decode('utf-8'))
            
            # Проверяем структуру данных
            if not isinstance(servers_data, list):
                raise ValueError("Неверная структура данных")
            
            # Данные корректны, теперь перешифровываем их с текущим ключом
            # и объединяем с текущими данными
            current_servers = []
            current_file = get_active_data_path()
            
            # Загружаем текущие данные, если файл существует
            if current_file and os.path.exists(current_file):
                try:
                    with open(current_file, 'rb') as f:
                        current_encrypted = f.read()
                    # decrypt_data ожидает строку, поэтому декодируем bytes в строку
                    current_decrypted = fernet.decrypt(current_encrypted).decode('utf-8')
                    current_servers = json.loads(current_decrypted)
                except Exception:
                    current_servers = []
            
            # КРИТИЧЕСКИ ВАЖНО: Перешифровываем все импортированные сервисы с текущим ключом
            reencrypted_servers_data = []
            for server in servers_data:
                reencrypted_server = re_encrypt_service_data(server, fernet_external, fernet)
                reencrypted_servers_data.append(reencrypted_server)
            
            # Заменяем servers_data на перешифрованные данные
            servers_data = reencrypted_servers_data
            
            # Получаем списки существующих IP адресов и имен для предотвращения дублей
            existing_ips = {server.get('ip', '') for server in current_servers if server.get('ip')}
            existing_names = {server.get('name', '') for server in current_servers if server.get('name')}
            
            # Находим максимальный ID среди существующих серверов
            max_id = 0
            for server in current_servers:
                if 'id' in server and isinstance(server['id'], int):
                    max_id = max(max_id, server['id'])
            
            # Фильтруем импортируемые сервера и присваиваем новые ID
            new_servers = []
            skipped_count = 0
            for server in servers_data:
                server_ip = server.get('ip', '')
                server_name = server.get('name', '')
                
                # Проверяем на дублирование по IP или имени
                if server_ip in existing_ips or server_name in existing_names:
                    skipped_count += 1
                    continue
                
                # Присваиваем новый уникальный ID
                max_id += 1
                server['id'] = max_id
                new_servers.append(server)
                
                # Добавляем в списки для отслеживания дублей
                if server_ip:
                    existing_ips.add(server_ip)
                if server_name:
                    existing_names.add(server_name)
            
            # Объединяем данные
            combined_servers = current_servers + new_servers
            
            # Создаем новый файл с объединенными данными
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"ai_services_merged_{timestamp}.enc"
            
            app_data_dir = get_app_data_dir()
            data_dir = os.path.join(app_data_dir, "data")
            os.makedirs(data_dir, exist_ok=True)
            
            file_path = os.path.join(data_dir, filename)
            
            # Шифруем объединенные данные нашим ключом
            json_string = json.dumps(combined_servers, ensure_ascii=False, indent=2)
            encrypted_with_our_key = fernet.encrypt(json_string.encode('utf-8'))
            with open(file_path, 'wb') as f:
                f.write(encrypted_with_our_key)
            
            # Обновляем конфигурацию
            app.config['active_data_file'] = file_path
            save_app_config()
            
            # Информируем пользователя о результате
            if new_servers:
                message = _('Успешно импортировано %(value1)s новых серверов!', value1=len(new_servers))
                if skipped_count > 0:
                    message += _(' Пропущено %(value1)s дублирующихся серверов.', value1=skipped_count)
                flash(message, 'success')
            else:
                flash(_('Все сервера из импортируемого файла уже существуют в вашем списке.'), 'info')
            
        except InvalidToken:
            flash(_('Ошибка: неверный ключ шифрования. Проверьте правильность введенного ключа.'), 'danger')
        except json.JSONDecodeError:
            flash(_('Ошибка: файл содержит некорректные данные.'), 'danger')
        except Exception as e:
            flash(_('Ошибка при импорте: %(value1)s', value1=str(e)), 'danger')
        finally:
            # Удаляем временный файл
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)
                
    except Exception as e:
        flash(_('Ошибка при обработке файла: %(value1)s', value1=str(e)), 'danger')
    
    return redirect('/settings')

@app.route('/data/detach', methods=['POST'])
def detach_data():
    """Открепляет текущий файл данных."""
    if app.config.get('active_data_file'):
        app.config['active_data_file'] = None
        save_app_config()
        flash(_('Файл данных успешно откреплен.'), 'info')
    
    return redirect('/')


@app.route('/check_ip/<ip_address>')
def check_ip(ip_address):
    try:
        ip_check_url = app.config.get('service_urls', {}).get('ip_check_api', 'https://ipinfo.io/{ip}/json').format(ip=ip_address)
        response = requests.get(ip_check_url, timeout=5)
        if response.status_code == 200:
            return jsonify(response.json())
        else:
            return jsonify({"error": f"Ошибка запроса: статус {response.status_code}"}), 500
    except requests.exceptions.RequestException as e:
        return jsonify({"error": f"Не удалось подключиться к сервису: {e}"}), 500

@app.route('/settings/change-key', methods=['POST'])
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def change_main_key():
    """Смена главного ключа с перешифровкой всех данных."""
    global SECRET_KEY, fernet  # Добавляем объявление глобальных переменных
    
    try:
        new_key = request.form.get('new_key', '').strip()
        confirm_key = request.form.get('confirm_key', '').strip()
        
        # Проверяем, что ключи совпадают
        if new_key != confirm_key:
            flash(_('Ошибка: ключи не совпадают.'), 'danger')
            return redirect('/settings')
        
        # Проверяем формат нового ключа
        if not new_key:
            flash(_('Ошибка: новый ключ не может быть пустым.'), 'danger')
            return redirect('/settings')
            
        try:
            # Проверяем, что новый ключ корректный для Fernet
            test_fernet = Fernet(new_key.encode())
        except Exception:
            flash(_('Ошибка: некорректный формат ключа. Ключ должен быть в формате Fernet.'), 'danger')
            return redirect('/settings')
        
        # Загружаем текущие данные с существующим ключом
        current_servers = load_ai_services()
        current_servers = [re_encrypt_service_data(item, fernet, test_fernet) for item in current_servers]
        def remove_display_fields(value):
            if isinstance(value, dict):
                return {k: remove_display_fields(v) for k, v in value.items() if not k.endswith('_decrypted')}
            if isinstance(value, list):
                return [remove_display_fields(v) for v in value]
            return value
        current_servers = remove_display_fields(current_servers)
        
        # Создаем резервную копию с временной меткой
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"backup_before_key_change_{timestamp}.enc"
        
        app_data_dir = get_app_data_dir()
        data_dir = os.path.join(app_data_dir, "data")
        backup_path = os.path.join(data_dir, backup_filename)
        
        # Создаем резервную копию
        if app.config.get('active_data_file') and os.path.exists(app.config['active_data_file']):
            shutil.copy2(app.config['active_data_file'], backup_path)
        
        # Сохраняем старые значения для отката в случае ошибки
        old_key = os.environ.get('SECRET_KEY')
        old_secret_key = SECRET_KEY
        old_fernet = fernet
        
        # Устанавливаем новый ключ в переменную окружения
        os.environ['SECRET_KEY'] = new_key
        
        # Обновляем файл .env в правильной директории
        is_frozen = getattr(sys, 'frozen', False)
        if is_frozen:
            # В упакованном приложении сохраняем .env в пользовательской директории данных
            app_data_dir = get_app_data_dir()
            env_file = os.path.join(app_data_dir, '.env')
        else:
            # В режиме разработки сохраняем в корне проекта
                env_file = '.env'
        
        env_lines = []
        
        if os.path.exists(env_file):
            with open(env_file, 'r', encoding='utf-8') as f:
                env_lines = f.readlines()
        
        # Обновляем или добавляем SECRET_KEY
        key_updated = False
        for i, line in enumerate(env_lines):
            if line.startswith('SECRET_KEY='):
                env_lines[i] = f'SECRET_KEY={new_key}\n'
                key_updated = True
                break
        
        if not key_updated:
            env_lines.append(f'SECRET_KEY={new_key}\n')
        
        try:
            with open(env_file, 'w', encoding='utf-8') as f:
                f.writelines(env_lines)
        except PermissionError:
            # Если не можем записать в основной файл, попробуем в пользовательской директории
            app_data_dir = get_app_data_dir()
            fallback_env_file = os.path.join(app_data_dir, '.env')
            with open(fallback_env_file, 'w', encoding='utf-8') as f:
                f.writelines(env_lines)
        
        # Создаем новый зашифрованный файл с новым ключом
        new_filename = f"ai_services_reencrypted_{timestamp}.enc"
        new_file_path = os.path.join(data_dir, new_filename)
        
        try:
            # Обновляем глобальные переменные СНАЧАЛА
            SECRET_KEY = new_key
            os.environ['SECRET_KEY'] = new_key
            fernet = Fernet(new_key.encode())
            
            # Перешифровываем данные с новым ключом
            with open(new_file_path, 'wb') as f:
                f.write(encrypt_data(json.dumps(current_servers)).encode())
            
            # Обновляем конфигурацию приложения
            app.config['active_data_file'] = new_file_path
            save_app_config()
            
            flash(_('✅ Ключ успешно изменен! Создан новый файл данных: %(value1)s. Резервная копия сохранена как: %(value2)s', value1=new_filename, value2=backup_filename), 'success')
            
        except Exception as e:
            # Откатываем ВСЕ изменения в случае ошибки
            os.environ['SECRET_KEY'] = old_key
            SECRET_KEY = old_secret_key
            fernet = old_fernet
            
            # Восстанавливаем старый .env файл
            old_env_lines = []
            for line in env_lines:
                if line.startswith('SECRET_KEY='):
                    old_env_lines.append(f'SECRET_KEY={old_key}\n')
                else:
                    old_env_lines.append(line)
            
            try:
                with open(env_file, 'w', encoding='utf-8') as f:
                    f.writelines(old_env_lines)
            except PermissionError:
                # Если не можем записать в основной файл, попробуем в пользовательской директории
                app_data_dir = get_app_data_dir()
                fallback_env_file = os.path.join(app_data_dir, '.env')
                with open(fallback_env_file, 'w', encoding='utf-8') as f:
                    f.writelines(old_env_lines)
            
            flash(_('Ошибка при перешифровке данных: %(value1)s. Изменения отменены.', value1=str(e)), 'danger')
            
    except Exception as e:
        flash(_('Ошибка при смене ключа: %(value1)s', value1=str(e)), 'danger')
    
    return redirect('/settings')

@app.route('/settings/verify-key-data', methods=['POST'])
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def verify_key_data():
    """Проверка соответствия ключа и данных без импорта."""
    try:
        uploaded_file = request.files.get('verify_file')
        test_key = request.form.get('verify_key', '').strip()
        
        if not uploaded_file or not test_key:
            flash(_('Необходимо выбрать файл и указать ключ для проверки.'), 'danger')
            return redirect('/settings')
        
        if not uploaded_file.filename.endswith('.enc'):
            flash(_('Неверный тип файла. Выберите файл .enc'), 'danger')
            return redirect('/settings')
        
        # Проверяем формат ключа
        try:
            test_fernet = Fernet(test_key.encode())
        except Exception:
            flash(_('❌ Некорректный формат ключа Fernet.'), 'danger')
            return redirect('/settings')
        
        # Читаем файл
        file_content = uploaded_file.read()
        
        try:
            # Пытаемся расшифровать
            decrypted_data = test_fernet.decrypt(file_content).decode()
            data = json.loads(decrypted_data)
            
            # Анализируем содержимое
            if isinstance(data, list):
                server_count = len(data)
                
                # Собираем информацию о серверах
                providers = set()
                server_names = []
                
                for server in data:
                    if isinstance(server, dict):
                        if 'provider' in server:
                            providers.add(server['provider'])
                        if 'name' in server:
                            server_names.append(server['name'])
                
                provider_list = ', '.join(sorted(providers)) if providers else _('Не указано')
                name_preview = ', '.join(server_names[:3])
                if len(server_names) > 3:
                    name_preview += _(' и еще %(count)s', count=len(server_names) - 3)
                
                flash(_('✅ Ключ подходит! Найдено серверов: %(value1)s. Провайдеры: %(value2)s. Серверы: %(value3)s', value1=server_count, value2=provider_list, value3=name_preview), 'success')
            else:
                flash(_('✅ Ключ подходит, но структура данных неожиданная.'), 'warning')
                
        except InvalidToken:
            flash(_('❌ Ключ не подходит к этому файлу данных.'), 'danger')
        except json.JSONDecodeError:
            flash(_('❌ Файл расшифрован, но содержит некорректные JSON данные.'), 'danger')
        except Exception as e:
            flash(_('❌ Ошибка при проверке: %(value1)s', value1=str(e)), 'danger')
            
    except Exception as e:
        flash(_('Ошибка при обработке файла: %(value1)s', value1=str(e)), 'danger')
    
    return redirect('/settings')

@app.route('/settings/generate-key', methods=['POST'])
@yubikey_auth.require_auth if yubikey_auth else (lambda f: f)
def generate_new_key():
    """Генерация нового случайного ключа Fernet."""
    try:
        new_key = Fernet.generate_key().decode()
        return jsonify({'success': True, 'key': new_key})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/shutdown')
def shutdown():
    os.kill(os.getpid(), signal.SIGINT)
    return 'Сервер выключается...'

@app.route('/clipboard', methods=['POST'])
def set_clipboard():
    try:
        payload = request.get_json(silent=True) or {}
        text = payload.get('text', '')
        if sys.platform == 'darwin':
            try:
                pbcopy_path = '/usr/bin/pbcopy'
                args = [pbcopy_path] if os.path.exists(pbcopy_path) else ['pbcopy']
                proc = subprocess.Popen(args, stdin=subprocess.PIPE)
                proc.communicate(input=(text or '').encode('utf-8'))
                if proc.returncode == 0:
                    return jsonify({'success': True})
                osa_script = f'set the clipboard to {json.dumps(text or "")}'
                rc = subprocess.call(['/usr/bin/osascript', '-e', osa_script])
                return jsonify({'success': rc == 0})
            except Exception:
                try:
                    osa_script = f'set the clipboard to {json.dumps(text or "")}'
                    rc = subprocess.call(['/usr/bin/osascript', '-e', osa_script])
                    return jsonify({'success': rc == 0})
                except Exception as e2:
                    return jsonify({'success': False, 'error': str(e2)}), 500
        else:
            try:
                import pyperclip
                pyperclip.copy(text or '')
                return jsonify({'success': True})
            except Exception as e:
                return jsonify({'success': False, 'error': str(e)}), 500
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

def _is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(('127.0.0.1', port))
            return True
        except OSError:
            return False

# --- Надёжный запуск сервера на свободном порте (без конфликтов) ---
SERVER_PORT = None
_WSGI_SERVER = None


def _start_flask_server():
    global SERVER_PORT, _WSGI_SERVER
    try:
        _WSGI_SERVER = make_server('127.0.0.1', 0, app, threaded=True)
        SERVER_PORT = _WSGI_SERVER.server_port
        print(f"🚀 Flask сервер запущен на http://127.0.0.1:{SERVER_PORT}")
        _WSGI_SERVER.serve_forever()
    except Exception as e:
        print(f"❌ Ошибка запуска Flask сервера: {e}")
        import traceback
        traceback.print_exc()

# Добавляем фильтры и тесты для Jinja2
def regex_replace(s, find, replace):
    """A non-optimal implementation of a regex replace."""
    return re.sub(find, replace, s)

def regex_search(pattern, string):
    """Check if the pattern matches the string."""
    return re.search(pattern, string) is not None

# Регистрация фильтров и тестов
app.jinja_env.filters['regex_replace'] = regex_replace
app.jinja_env.tests['regex_search'] = regex_search

@app.route('/yubikey/login', methods=['GET', 'POST'])
def yubikey_login():
    """Обработчик входа YubiKey с улучшенной обработкой ошибок"""
    try:
        print(f"🔍 yubikey_login: method={request.method}, yubikey_auth={yubikey_auth is not None}")
        
        # Проверяем статус сети для передачи в шаблон
        is_online = check_internet_connection()
        
        # Если YubiKey включен, но ключи не настроены, направляем в настройки
        try:
            if yubikey_auth and yubikey_auth.enabled and len(yubikey_auth.get_keys()) == 0:
                flash('YubiKey ключи не настроены. Укажите Client ID и Secret Key в разделе «Настройки».', 'warning')
                return redirect('/settings')
        except Exception:
            pass
        
        if request.method == 'POST':
            otp = request.form.get('otp', '').strip()
            print(f"🔍 Проверка OTP: {otp[:10]}... (длина: {len(otp)})")
            
            if not otp:
                print("⚠️ OTP не предоставлен")
                flash('Введите OTP от YubiKey', 'danger')
                return render_template('yubikey_login.html', is_online=is_online)
                
            try:
                if yubikey_auth:
                    success, message = yubikey_auth.verify_otp(otp)
                    if success:
                        session['yubikey_authenticated'] = True
                        print("✅ YubiKey аутентификация успешна")
                        flash('Аутентификация YubiKey успешна!', 'success')
                        return redirect('/')
                    else:
                        print(f"❌ YubiKey аутентификация неуспешна: {message}")
                        flash(f'Неверный OTP: {message}', 'danger')
                else:
                    print("❌ YubiKey модуль не инициализирован")
                    flash('YubiKey модуль не доступен', 'danger')
            except Exception as e:
                print(f"❌ Ошибка при проверке OTP: {e}")
                import traceback
                traceback.print_exc()
                flash(f'Ошибка при проверке OTP: {e}', 'error')
        
        print("✅ Рендеринг страницы входа YubiKey")
        try:
            is_dev = bool(os.getenv('FLASK_ENV') == 'development' or app.debug)
        except Exception:
            is_dev = False
        allowed_ids = []
        try:
            if yubikey_auth and hasattr(yubikey_auth, 'allowed_public_ids'):
                allowed_ids = sorted(list(yubikey_auth.allowed_public_ids))
        except Exception:
            allowed_ids = []
        return render_template('yubikey_login.html', is_online=is_online, is_dev=is_dev, allowed_public_ids=allowed_ids)
        
    except Exception as e:
        print(f"❌ Критическая ошибка в yubikey_login: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при обработке запроса', 'error')
        try:
            is_dev = bool(os.getenv('FLASK_ENV') == 'development' or app.debug)
        except Exception:
            is_dev = False
        allowed_ids = []
        try:
            if yubikey_auth and hasattr(yubikey_auth, 'allowed_public_ids'):
                allowed_ids = sorted(list(yubikey_auth.allowed_public_ids))
        except Exception:
            allowed_ids = []
        return render_template('yubikey_login.html', is_online=check_internet_connection(), is_dev=is_dev, allowed_public_ids=allowed_ids)

@app.route('/yubikey/logout')
def yubikey_logout():
    session.pop('yubikey_authenticated', None)
    flash('Вы вышли из системы', 'info')
    return redirect('/yubikey/login')

@app.route('/yubikey/setup', methods=['GET', 'POST'])
def yubikey_setup():
    if not yubikey_auth:
        flash('YubiKey модуль не доступен', 'danger')
        return redirect('/')
        
    if request.method == 'POST':
        client_id = request.form.get('client_id', '').strip()
        secret_key = request.form.get('secret_key', '').strip()
        key_name = request.form.get('key_name', '').strip()
        public_id_input = request.form.get('public_id', '').strip()
        public_ids = []
        if public_id_input:
            candidates = [p.strip() for p in public_id_input.split(',') if p.strip()]
            try:
                modhex12 = re.compile(r'^[cbdefghijklnrtuv]{12}$')
                public_ids = [p for p in candidates if modhex12.match(p)]
            except Exception:
                public_ids = candidates

        # Ветвь 1: обновление списка разрешённых public id без добавления ключа
        if (not client_id and not secret_key) and public_ids:
            try:
                for pid in public_ids:
                    yubikey_auth.allowed_public_ids.add(pid)
                yubikey_auth.save_config()
                flash('Список разрешённых public id обновлён', 'success')
            except Exception as e:
                flash(f'Ошибка сохранения public id: {e}', 'danger')
        # Ветвь 2: добавление ключа (и при необходимости public id)
        elif client_id and secret_key:
            if yubikey_auth.add_key(client_id, secret_key, key_name, public_ids=public_ids or None):
                try:
                    if public_ids:
                        for pid in public_ids:
                            yubikey_auth.allowed_public_ids.add(pid)
                        yubikey_auth.save_config()
                except Exception:
                    pass
                flash('YubiKey успешно добавлен!', 'success')
            else:
                flash('Ошибка при добавлении ключа', 'danger')
        else:
            flash('Укажите Client ID и Secret Key или только публичный ID(ы) для ограничения доступа', 'warning')
    
    # Передаем данные для отображения
    keys = yubikey_auth.get_keys() if yubikey_auth else []
    return render_template('yubikey_setup.html', yubikey_auth=yubikey_auth, keys=keys)

@app.route('/yubikey/remove/<int:key_index>', methods=['POST'])
def yubikey_remove_key(key_index):
    if yubikey_auth:
        removed_key = yubikey_auth.remove_key(key_index)
        if removed_key:
            flash(f'Ключ "{removed_key["name"]}" удален', 'success')
        else:
            flash('Ошибка при удалении ключа', 'danger')
    return redirect('/yubikey/setup')

@app.route('/yubikey/instructions')
def yubikey_instructions():
    return render_template('yubikey_instructions.html')

@app.route('/secret/login', methods=['POST'])
def secret_login():
    if not yubikey_auth:
        return jsonify({'success': False, 'message': _('YubiKey модуль не доступен')}), 400
    remaining = yubikey_auth.get_secret_login_block_remaining()
    if remaining:
        return jsonify({'success': False, 'blocked': True, 'remaining_seconds': remaining,
                        'message': _('Слишком много попыток. Временная блокировка.')}), 429
    success, message = yubikey_auth.secret_authenticate(request.form.get('pin', '').strip())
    log_security_event('PIN_LOGIN' if success else 'PIN_LOGIN_FAIL', 'Secret PIN', request.remote_addr)
    return jsonify({'success': success, 'message': _(message)}), 200 if success else 400

@app.route('/secret/change_pin', methods=['POST'])
def change_secret_pin():
    if not yubikey_auth:
        return jsonify({'success': False, 'message': _('YubiKey модуль не доступен')}), 400
    if yubikey_auth.enabled and not yubikey_auth.is_authenticated():
        return jsonify({'success': False, 'message': _('Сначала войдите в приложение, затем меняйте PIN.')}), 401
    new_pin = request.form.get('new_pin1', '').strip()
    if new_pin != request.form.get('new_pin2', '').strip():
        return jsonify({'success': False, 'message': _('Новые PIN-коды не совпадают')})
    success, message = yubikey_auth.change_secret_pin(request.form.get('old_pin', '').strip(), new_pin)
    return jsonify({'success': success, 'message': _(message)})

if __name__ == "__main__":
    try:
        # Выполняем проверку и миграцию при старте приложения
        print("🔄 Выполнение миграции данных...")
        migrate_data()
        
        # Запускаем Flask в отдельном потоке
        print("🔄 Запуск Flask в отдельном потоке...")
        flask_thread = threading.Thread(target=_start_flask_server)
        flask_thread.daemon = True
        flask_thread.start()
        
        # Ждём, пока сервер поднимется и задаст порт
        for startup_attempt in range(300):  # до 15 с на медленных машинах
            if SERVER_PORT:
                break
            time.sleep(0.05)

        def on_closing():
            print("Окно закрывается, отправка запроса на выключение...")
            try:
                # Отправляем запрос на выключение, чтобы корректно остановить сервер
                requests.get(f'http://127.0.0.1:{SERVER_PORT}/shutdown', timeout=1)
            except requests.exceptions.RequestException:
                # Это нормально, так как сервер умрет до получения ответа
                pass

        # Создаем окно PyWebView
        print("🔄 Создание GUI окна...")
        window = webview.create_window(
            'AllManagerC',
            f'http://127.0.0.1:{SERVER_PORT or 5050}',
            width=1280,
            height=800,
            resizable=True
        )
        window.events.closing += on_closing

        # Запускаем GUI
        print("🚀 Запуск GUI приложения...")
        webview.start(debug=False) # debug=True может помочь с отладкой, если что-то пойдет не так

        # После закрытия окна PyWebView, главный поток продолжится здесь.
        print("Приложение закрыто.")
    except Exception as e:
        print(f"❌ Критическая ошибка при запуске приложения: {e}")
        import traceback
        traceback.print_exc()
        input("Нажмите Enter для выхода...")
