"""
Saca el token para que el bot suba las planillas a Drive con tu cuenta de Google.

Hace falta una sola vez. La cuenta de servicio del bot no tiene espacio propio en
Drive, así que no puede crear archivos nuevos en una carpeta de "Mi unidad". Con
este token sube como si fueras vos, y las planillas quedan a tu nombre.

Cómo usarlo (en tu compu, no en Railway):
  1. En Google Cloud, en el mismo proyecto del bot: "APIs y servicios" → "Credenciales"
     → "Crear credenciales" → "ID de cliente de OAuth" → tipo "App de escritorio".
     Descargá el JSON y guardalo al lado de este archivo como client_secret.json.
     (Si te pide configurar la pantalla de consentimiento, elegí "Externo", sumá tu
     mail como usuario de prueba y publicala en "Producción" para que el token no venza.)
  2. pip install google-auth-oauthlib
  3. python obtener_token_drive.py
     Se abre el navegador: entrá con la cuenta dueña de la carpeta Planillas y aceptá.
  4. Copiá las tres variables que imprime a Railway y reiniciá el bot.
  5. Probá con /testdrive.
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ['https://www.googleapis.com/auth/drive']


def main(ruta='client_secret.json'):
    flow = InstalledAppFlow.from_client_secrets_file(ruta, SCOPES)
    creds = flow.run_local_server(port=0, access_type='offline', prompt='consent')
    with open(ruta) as f:
        datos = json.load(f)
    cliente = datos.get('installed') or datos.get('web') or {}
    print("\nPegá estas tres variables en Railway:\n")
    print(f"GOOGLE_OAUTH_CLIENT_ID={cliente.get('client_id')}")
    print(f"GOOGLE_OAUTH_CLIENT_SECRET={cliente.get('client_secret')}")
    print(f"GOOGLE_OAUTH_REFRESH_TOKEN={creds.refresh_token}")


if __name__ == '__main__':
    main(*sys.argv[1:2])
