import gzip
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

import tests.base  # noqa: F401
from davis_monitor import config, respaldo as R
from davis_monitor.basedatos import EscritorSQLite, fila_evento
from davis_monitor.protocolo import decodificar


class TestRespaldo(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.p = mock.patch.object(R, "DIR_RESPALDOS", os.path.join(self.base, "respaldos"))
        self.p.start()
        config.RUTAS.crear()
        for f in (config.RUTAS.db, config.RUTAS.db_migrada):
            for suf in ("", "-wal", "-shm"):
                if os.path.exists(f + suf):
                    os.remove(f + suf)

    def tearDown(self):
        self.p.stop()

    def test_respaldo_en_caliente_y_restauracion(self):
        w = EscritorSQLite(config.RUTAS.db, intervalo_commit=0.05)
        lec = decodificar(bytes.fromhex("8005813339007F03"))
        for i in range(500):
            w.evento(fila_evento(time.time() + i, lec, 0.0))
        time.sleep(1.5)
        sigue = threading.Event()

        def escribir():   # el receptor sigue escribiendo mientras se respalda
            i = 0
            while not sigue.is_set():
                w.evento(fila_evento(time.time() + 1000 + i, lec, 0.0)); i += 1; time.sleep(0.002)
        t = threading.Thread(target=escribir); t.start()
        try:
            man = R.respaldar()
        finally:
            sigue.set(); t.join(); w.cerrar()
        self.assertEqual(man["archivos"]["eventos"]["integridad"], "ok")
        self.assertGreaterEqual(man["archivos"]["eventos"]["tablas"]["eventos"], 500)
        self.assertEqual(R.verificar(), [])
        # restaurar: descomprimir y abrir
        snap = R.instantaneas()[-1]
        destino = os.path.join(self.base, "restaurada.db")
        with gzip.open(os.path.join(R.DIR_RESPALDOS, snap, "eventos_davis.db.gz")) as fi, open(destino, "wb") as fo:
            shutil.copyfileobj(fi, fo)
        n = sqlite3.connect(destino).execute("SELECT COUNT(*) FROM eventos").fetchone()[0]
        self.assertEqual(n, man["archivos"]["eventos"]["tablas"]["eventos"])

    def test_detecta_archivo_danado(self):
        EscritorSQLite(config.RUTAS.db).cerrar()
        R.respaldar()
        snap = R.instantaneas()[-1]
        ruta = os.path.join(R.DIR_RESPALDOS, snap, "eventos_davis.db.gz")
        with open(ruta, "r+b") as f:
            f.seek(30); f.write(b"\x00\xff\x00\xff")
        self.assertTrue(any("SHA-256" in p for p in R.verificar()))

    def test_retencion(self):
        os.makedirs(R.DIR_RESPALDOS)
        hoy = datetime(2026, 11, 3, 3, 0)
        for d in range(120):   # 120 días de respaldos diarios
            n = (hoy - timedelta(days=d)).strftime(R.FMT)
            os.makedirs(os.path.join(R.DIR_RESPALDOS, n))
            open(os.path.join(R.DIR_RESPALDOS, n, "manifiesto.json"), "w").write("{}")
        R.podar()
        quedan = R.instantaneas()
        self.assertLessEqual(len(quedan), R.RETENER_DIARIOS + R.RETENER_SEMANAS + R.RETENER_MESES)
        self.assertIn(hoy.strftime(R.FMT), quedan)                              # el más reciente
        self.assertIn((hoy - timedelta(days=6)).strftime(R.FMT), quedan)        # 7 diarios
        self.assertTrue(any(q.startswith("2026-07") for q in quedan))           # mensual antiguo
        self.assertGreaterEqual(len(quedan), 10)



class TestRespaldoRemoto(unittest.TestCase):
    """Copia fuera de la Pi con rclone (simulado)."""
    def setUp(self):
        self.base = os.path.join(tempfile.mkdtemp(), "respaldos")
        for n in ("2026-12-08_1317", "2026-12-09_1317"):
            os.makedirs(os.path.join(self.base, n))
            open(os.path.join(self.base, n, "manifiesto.json"), "w").write("{}")
        self.ps = [mock.patch.object(R, "DIR_RESPALDOS", self.base), mock.patch.object(R, "REMOTO", "davis-cifrado:")]
        for x in self.ps:
            x.start()

    def tearDown(self):
        for x in self.ps:
            x.stop()

    def _ok(self, rc=0, err=""):
        return mock.patch.object(R.subprocess, "run", return_value=mock.Mock(returncode=rc, stderr=err, stdout=""))

    def test_sube_sin_sobrescribir_ni_borrar(self):
        self.assertFalse(R.remoto_al_dia())
        with self._ok() as run:
            R.subir_remoto()
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[:4], ["rclone", "copy", self.base, "davis-cifrado:davis_respaldos"])
        self.assertIn("--ignore-existing", cmd)
        self.assertNotIn("sync", cmd)
        self.assertIn(".*", cmd)   # las marcas y el candado no se suben
        self.assertTrue(R.remoto_al_dia())

    def test_fallo_no_marca_y_avisa_una_vez_al_dia(self):
        with self._ok(1, "AccessDenied"), self.assertRaisesRegex(RuntimeError, "AccessDenied"):
            R.subir_remoto()
        self.assertFalse(R.remoto_al_dia())
        with mock.patch("davis_monitor.alertas.Notificador") as N:
            R._avisar_fallo_remoto(RuntimeError("x"))
            R._avisar_fallo_remoto(RuntimeError("x"))
        self.assertEqual(N.return_value.enviar.call_count, 1)

    def test_sin_rclone_instalado(self):
        with mock.patch.object(R.subprocess, "run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(RuntimeError, "no está instalado"):
                R.subir_remoto()

    def test_sin_remoto_no_hace_nada(self):
        with mock.patch.object(R, "REMOTO", ""), self._ok() as run:
            R.subir_remoto()
            self.assertTrue(R.remoto_al_dia())
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
