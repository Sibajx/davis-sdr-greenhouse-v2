"""Cuentas, sesiones y auditoría del dashboard (SQLite en datos/web/usuarios.db).

Seguridad (el sitio queda expuesto a internet vía Cloudflare):
  * Contraseñas con scrypt (hashlib, N=2^14, r=8, p=1) + sal aleatoria por usuario.
  * La cookie lleva un token aleatorio de 256 bits; en la base se guarda solo
    su SHA-256 (si alguien copia la base, no puede usar las sesiones).
  * Token CSRF por sesión, exigido en toda petición que modifica algo.
  * Bloqueo: 5 intentos fallidos → 15 min, por usuario y por IP.
  * Comparaciones en tiempo constante; mismo mensaje de error para usuario
    inexistente y contraseña incorrecta.
"""
import hashlib
import hmac
import ipaddress
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Optional

ROLES = ("admin", "usuario")
MIN_LARGO_CLAVE = 10
MAX_INTENTOS = 5             # fallos por usuario+IP
MAX_INTENTOS_IP = 20         # fallos por IP (el lab sale por 1 sola IP: con 5 se bloqueaba a todos)
MAX_INTENTOS_CUENTA = 30     # fallos por cuenta desde cualquier IP (frena a quien rota IPs)
MAX_INTENTOS_CLAVE_ACTUAL = 5  # fallos de la clave actual al cambiarla, por usuario
BLOQUEO_SEG = 15 * 60
SESION_MAX_SEG = 7 * 86400   # vida máxima aunque la sesión se renueve sin parar
MAX_CLAVES_FALLOS = 5000     # tope del registro de fallos en memoria
MAX_DISPOSITIVOS = 20        # dispositivos recordados por usuario
_RE_USUARIO = re.compile(r"^[a-zA-Z0-9._-]{3,32}$")

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY,
    usuario TEXT UNIQUE NOT NULL COLLATE NOCASE,
    nombre TEXT NOT NULL DEFAULT '',
    rol TEXT NOT NULL CHECK (rol IN ('admin','usuario')),
    hash TEXT NOT NULL,
    activo INTEGER NOT NULL DEFAULT 1,
    creado REAL NOT NULL,
    ultimo_acceso REAL,
    cambiar_clave INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sesiones (
    token_sha TEXT PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    csrf TEXT NOT NULL,
    creada REAL NOT NULL,
    expira REAL NOT NULL,
    ip TEXT
);
CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    usuario TEXT,
    ip TEXT,
    accion TEXT NOT NULL,
    detalle TEXT
);
CREATE INDEX IF NOT EXISTS idx_auditoria_ts ON auditoria(ts);
CREATE TABLE IF NOT EXISTS dispositivos (
    token_sha TEXT PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    creado REAL NOT NULL
);
"""


def hash_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.scrypt(clave.encode(), salt=sal, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${sal.hex()}${h.hex()}"


def verificar_clave(clave: str, guardado: str) -> bool:
    try:
        _alg, n, r, p, sal, h = guardado.split("$")
        calc = hashlib.scrypt(clave.encode(), salt=bytes.fromhex(sal), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc.hex(), h)
    except (ValueError, TypeError):
        return False


# hash señuelo para que "usuario inexistente" tarde lo mismo que "clave mala"
_HASH_SENUELO = hash_clave(secrets.token_hex(16))


def clave_ip(ip: str) -> str:
    """IPv4 tal cual; IPv6 por su /64 (una conexión doméstica tiene un /64 entero: sin esto,
    cada dirección del bloque contaría como una IP nueva para los topes)."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return ip or ""
    if a.version == 6:
        if a.ipv4_mapped:
            return str(a.ipv4_mapped)
        return str(ipaddress.ip_network(f"{a}/64", strict=False))
    return str(a)


def validar_clave_nueva(clave: str) -> Optional[str]:
    if len(clave) < MIN_LARGO_CLAVE:
        return f"La contraseña debe tener al menos {MIN_LARGO_CLAVE} caracteres"
    if clave.isdigit() or clave.isalpha():
        return "La contraseña debe combinar letras y números o símbolos"
    return None


class Autenticador:
    def __init__(self, ruta_db: str, horas_sesion: float = 12.0):
        self.ruta = ruta_db
        self.duracion = horas_sesion * 3600
        self._lock = threading.Lock()
        self._fallos: dict = {}   # clave ('u:nombre' | 'ip:x.x.x.x') → [conteo, desde]
        with self._con() as c:
            c.executescript(_ESQUEMA)

    @contextmanager
    def _con(self):
        """Conexión corta: confirma (o revierte) la transacción y SIEMPRE se cierra.
        (El `with` nativo de sqlite3 confirma pero no cierra → fuga de descriptores.)"""
        c = sqlite3.connect(self.ruta, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            with c:
                yield c
        finally:
            c.close()

    # ------------------------------------------------------------ auditoría
    def auditar(self, accion: str, usuario: str = None, ip: str = None, detalle: str = None) -> None:
        with self._con() as c:
            c.execute("INSERT INTO auditoria (ts, usuario, ip, accion, detalle) VALUES (?,?,?,?,?)",
                      (time.time(), usuario, ip, accion, (detalle or "")[:500]))

    def auditoria(self, limite: int = 200) -> list:
        with self._con() as c:
            return [dict(r) for r in c.execute(
                "SELECT ts, usuario, ip, accion, detalle FROM auditoria ORDER BY id DESC LIMIT ?", (limite,))]

    # ------------------------------------------------------------ usuarios
    def crear_usuario(self, usuario: str, clave: str, rol: str = "usuario", nombre: str = "",
                      cambiar_clave: bool = False) -> int:
        if not _RE_USUARIO.match(usuario or ""):
            raise ValueError("Usuario: 3 a 32 caracteres, solo letras, números, punto, guion y guion bajo")
        if rol not in ROLES:
            raise ValueError("Rol inválido")
        err = validar_clave_nueva(clave)
        if err:
            raise ValueError(err)
        try:
            with self._con() as c:
                cur = c.execute("INSERT INTO usuarios (usuario, nombre, rol, hash, creado, cambiar_clave) "
                                "VALUES (?,?,?,?,?,?)",
                                (usuario, nombre.strip()[:80], rol, hash_clave(clave), time.time(),
                                 int(cambiar_clave)))
                return cur.lastrowid
        except sqlite3.IntegrityError:
            raise ValueError("Ese usuario ya existe")

    def listar(self) -> list:
        with self._con() as c:
            return [dict(r) for r in c.execute(
                "SELECT id, usuario, nombre, rol, activo, creado, ultimo_acceso, cambiar_clave "
                "FROM usuarios ORDER BY usuario")]

    def obtener(self, uid: int) -> Optional[dict]:
        with self._con() as c:
            r = c.execute("SELECT id, usuario, nombre, rol, activo, cambiar_clave FROM usuarios WHERE id=?",
                          (uid,)).fetchone()
            return dict(r) if r else None

    def _admins_activos(self, c) -> int:
        return c.execute("SELECT COUNT(*) FROM usuarios WHERE rol='admin' AND activo=1").fetchone()[0]

    def actualizar(self, uid: int, rol: str = None, activo: bool = None, nombre: str = None) -> None:
        with self._con() as c:
            # BEGIN IMMEDIATE toma el candado de escritura ANTES de contar admins: dos admins que
            # se quitan el rol a la vez ya no pueden ver los dos "quedan 2" y dejar el sistema sin admin.
            c.execute("BEGIN IMMEDIATE")
            actual = c.execute("SELECT rol, activo FROM usuarios WHERE id=?", (uid,)).fetchone()
            if not actual:
                raise ValueError("Usuario no encontrado")
            quita_admin = actual["rol"] == "admin" and actual["activo"] and (
                (rol is not None and rol != "admin") or (activo is not None and not activo))
            if quita_admin and self._admins_activos(c) <= 1:
                raise ValueError("No se puede dejar el sistema sin ningún administrador activo")
            if rol is not None:
                if rol not in ROLES:
                    raise ValueError("Rol inválido")
                c.execute("UPDATE usuarios SET rol=? WHERE id=?", (rol, uid))
            if activo is not None:
                c.execute("UPDATE usuarios SET activo=? WHERE id=?", (int(bool(activo)), uid))
                if not activo:
                    c.execute("DELETE FROM sesiones WHERE usuario_id=?", (uid,))
            if nombre is not None:
                c.execute("UPDATE usuarios SET nombre=? WHERE id=?", (nombre.strip()[:80], uid))

    def eliminar(self, uid: int) -> None:
        with self._con() as c:
            c.execute("BEGIN IMMEDIATE")   # ver actualizar()
            r = c.execute("SELECT rol, activo FROM usuarios WHERE id=?", (uid,)).fetchone()
            if not r:
                raise ValueError("Usuario no encontrado")
            if r["rol"] == "admin" and r["activo"] and self._admins_activos(c) <= 1:
                raise ValueError("No se puede eliminar al último administrador")
            c.execute("DELETE FROM usuarios WHERE id=?", (uid,))

    def cambiar_clave(self, uid: int, nueva: str, forzar_cambio: bool = False) -> None:
        err = validar_clave_nueva(nueva)
        if err:
            raise ValueError(err)
        with self._con() as c:
            c.execute("UPDATE usuarios SET hash=?, cambiar_clave=? WHERE id=?",
                      (hash_clave(nueva), int(forzar_cambio), uid))
            c.execute("DELETE FROM sesiones WHERE usuario_id=?", (uid,))  # cierra todas sus sesiones

    def verificar(self, uid: int, clave: str) -> bool:
        with self._con() as c:
            r = c.execute("SELECT hash FROM usuarios WHERE id=?", (uid,)).fetchone()
        return verificar_clave(clave or "", r["hash"] if r else _HASH_SENUELO) and r is not None

    def verificar_actual(self, uid: int, clave: str) -> bool:
        """Como `verificar`, pero con tope de fallos por usuario (para cambiar la propia clave).
        Lanza PermissionError al pasar el tope: con una cookie robada no se puede adivinar la clave."""
        k, ahora = f"cc:{uid}", time.time()
        with self._lock:
            if self._bloqueado(k, ahora, MAX_INTENTOS_CLAVE_ACTUAL):
                raise PermissionError("Demasiados intentos. Inicia sesión de nuevo en 15 minutos.")
            self._registrar_fallo(k, ahora)   # cuenta antes de scrypt, igual que el login
        ok = self.verificar(uid, clave)
        if ok:
            with self._lock:
                self._fallos.pop(k, None)
        return ok

    def hay_usuarios(self) -> bool:
        with self._con() as c:
            return c.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] > 0

    # ------------------------------------------------------------ login / sesiones
    def _bloqueado(self, clave: str, ahora: float, tope: int = MAX_INTENTOS) -> bool:
        f = self._fallos.get(clave)
        if not f:
            return False
        if ahora - f[1] > BLOQUEO_SEG:
            self._fallos.pop(clave, None)
            return False
        return f[0] >= tope

    def _registrar_fallo(self, clave: str, ahora: float) -> None:
        if clave not in self._fallos and len(self._fallos) >= MAX_CLAVES_FALLOS:
            # Purga: primero lo vencido; luego lo más viejo que NO esté bloqueando (si se soltara
            # un bloqueo, llenar el registro con basura serviría para seguir probando claves).
            for k in [k for k, v in self._fallos.items() if ahora - v[1] > BLOQUEO_SEG]:
                self._fallos.pop(k, None)
            if len(self._fallos) >= MAX_CLAVES_FALLOS:
                vivos = sorted((v[1], k) for k, v in self._fallos.items() if v[0] < MAX_INTENTOS)
                sobran = len(self._fallos) - MAX_CLAVES_FALLOS + 1
                if len(vivos) < sobran:   # casi todo está bloqueando: se falla cerrado
                    raise PermissionError("Demasiados intentos. Espera 15 minutos.")
                for _, k in vivos[:sobran]:
                    self._fallos.pop(k, None)
        f = self._fallos.get(clave)
        if not f or ahora - f[1] > BLOQUEO_SEG:
            self._fallos[clave] = [1, ahora]
        else:
            f[0] += 1

    def _dispositivo_conocido(self, nombre: str, dispositivo: Optional[str]) -> bool:
        if not dispositivo:
            return False
        with self._con() as c:
            return c.execute("SELECT 1 FROM dispositivos d JOIN usuarios u ON u.id=d.usuario_id "
                             "WHERE d.token_sha=? AND u.usuario=?",
                             (hashlib.sha256(dispositivo.encode()).hexdigest(), nombre)).fetchone() is not None

    def _recordar_dispositivo(self, c, uid: int, ahora: float) -> str:
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO dispositivos (token_sha, usuario_id, creado) VALUES (?,?,?)",
                  (hashlib.sha256(token.encode()).hexdigest(), uid, ahora))
        c.execute("DELETE FROM dispositivos WHERE usuario_id=? AND token_sha NOT IN (SELECT token_sha FROM "
                  "dispositivos WHERE usuario_id=? ORDER BY creado DESC LIMIT ?)", (uid, uid, MAX_DISPOSITIVOS))
        return token

    def iniciar_sesion(self, usuario: str, clave: str, ip: str, dispositivo: Optional[str] = None) -> dict:
        """Devuelve {'token','csrf','usuario','dispositivo'} o lanza PermissionError con mensaje genérico.
        `dispositivo` es la cookie que se entrega tras un login correcto: un dispositivo que ya
        entró antes no queda sujeto al tope por cuenta, así nadie puede dejar fuera al dueño."""
        ahora = time.time()
        # Tres contadores: usuario+IP (5), IP (20) y cuenta desde cualquier IP (30).
        # Fallar 5 veces con el nombre del admin desde una IP no lo deja fuera desde otra;
        # el de IP frena a quien prueba muchos usuarios, y el de cuenta a quien rota IPs.
        nombre, kip = (usuario or "").lower(), clave_ip(ip)
        ku, ki, kc = f"u:{nombre}|{kip}", f"ip:{kip}", f"c:{nombre}"
        topes = [(ku, MAX_INTENTOS, "usuario_ip"), (ki, MAX_INTENTOS_IP, "ip")]
        conocido = self._dispositivo_conocido(nombre, dispositivo)
        if not conocido:
            topes.append((kc, MAX_INTENTOS_CUENTA, "cuenta"))
        with self._lock:
            for k, tope, motivo in topes:
                if self._bloqueado(k, ahora, tope):
                    self.auditar("login_bloqueado", usuario, ip, motivo)
                    raise PermissionError("Demasiados intentos. Espera 15 minutos.")
            # El intento cuenta ANTES de scrypt: así N logins en paralelo no pasan
            # todos el chequeo de bloqueo a la vez (antes se probaban N claves en vez de 5).
            for k in (ku, ki, kc):
                self._registrar_fallo(k, ahora)
        with self._con() as c:
            r = c.execute("SELECT * FROM usuarios WHERE usuario=?", (usuario or "",)).fetchone()
        ok = verificar_clave(clave or "", r["hash"] if r else _HASH_SENUELO) and r is not None and r["activo"]
        if not ok:
            self.auditar("login_fallido", usuario, ip)
            raise PermissionError("Usuario o contraseña incorrectos")
        with self._lock:
            self._fallos.pop(ku, None)
            self._fallos.pop(f"cc:{r['id']}", None)   # entrar con la clave prueba que es el dueño
            for k in (ki, kc):   # un login correcto no gasta el cupo de la IP ni el de la cuenta
                f = self._fallos.get(k)
                if f and f[0] > 0:
                    f[0] -= 1
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        with self._con() as c:
            c.execute("DELETE FROM sesiones WHERE expira < ?", (ahora,))
            c.execute("INSERT INTO sesiones (token_sha, usuario_id, csrf, creada, expira, ip) VALUES (?,?,?,?,?,?)",
                      (hashlib.sha256(token.encode()).hexdigest(), r["id"], csrf, ahora, ahora + self.duracion, ip))
            c.execute("UPDATE usuarios SET ultimo_acceso=? WHERE id=?", (ahora, r["id"]))
            disp = dispositivo if conocido else self._recordar_dispositivo(c, r["id"], ahora)
        self.auditar("login", r["usuario"], ip)
        return {"token": token, "csrf": csrf, "usuario": self._publico(r), "dispositivo": disp}

    def sesion(self, token: Optional[str]) -> Optional[dict]:
        if not token or len(token) > 100:
            return None
        ahora = time.time()
        sha = hashlib.sha256(token.encode()).hexdigest()
        with self._con() as c:
            r = c.execute("SELECT s.csrf, s.expira, s.creada AS sesion_creada, u.* FROM sesiones s "
                          "JOIN usuarios u ON u.id=s.usuario_id WHERE s.token_sha=?", (sha,)).fetchone()
            if not r or r["expira"] < ahora or not r["activo"] or ahora - r["sesion_creada"] > SESION_MAX_SEG:
                if r:
                    c.execute("DELETE FROM sesiones WHERE token_sha=?", (sha,))
                return None
            # expiración deslizante: se renueva si queda menos de la mitad
            if r["expira"] - ahora < self.duracion / 2:
                c.execute("UPDATE sesiones SET expira=? WHERE token_sha=?", (ahora + self.duracion, sha))
        d = self._publico(r)
        d["csrf"] = r["csrf"]
        return d

    def cerrar_sesion(self, token: Optional[str]) -> None:
        if token:
            with self._con() as c:
                c.execute("DELETE FROM sesiones WHERE token_sha=?", (hashlib.sha256(token.encode()).hexdigest(),))

    @staticmethod
    def _publico(r) -> dict:
        return {"id": r["id"], "usuario": r["usuario"], "nombre": r["nombre"], "rol": r["rol"],
                "cambiar_clave": bool(r["cambiar_clave"])}
