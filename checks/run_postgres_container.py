"""Run a synthetic drill in an ephemeral, loopback-only PostgreSQL container."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from uuid import uuid4

from sqlalchemy.engine import URL


def run():
    name = 'sendybuddy-recovery-' + uuid4().hex[:12]
    env = dict(os.environ)
    env['POSTGRES_PASSWORD'] = secrets.token_urlsafe(32)
    started = False
    try:
        subprocess.run(['docker','run','--detach','--rm','--name',name,
                        '--publish','127.0.0.1::5432','--env','POSTGRES_PASSWORD',
                        '--tmpfs','/var/lib/postgresql/data:rw',
                        'postgres:17@sha256:00bac32e99d4924150fa2a55aa5ae7ef0cea493b04f9484af55219ca20152a57'],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        started = True
        for _ in range(60):
            ready = subprocess.run(['docker','exec',name,'pg_isready','-U','postgres'],
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError('Disposable PostgreSQL did not start')
        port = subprocess.check_output(['docker','port',name,'5432/tcp'],text=True).strip().rsplit(':',1)[1]
        url = URL.create('postgresql',username='postgres',password=env['POSTGRES_PASSWORD'],host='127.0.0.1',port=int(port),database='postgres')
        env['SB_TEST_ADMIN_URL'] = url.render_as_string(hide_password=False)
        env['SB_TEST_PG_CONTAINER'] = name
        env['SB_DRILL_REPORT'] = str(Path(__file__).resolve().parents[2]/'outputs/application-readiness/postgres-recovery.json')
        subprocess.run([sys.executable,'-m','checks.postgres_drill'],env=env,check=True)
    finally:
        if started:
            subprocess.run(['docker','stop',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)


if __name__ == '__main__':
    run()
