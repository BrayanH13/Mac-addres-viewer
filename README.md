MAC Address Viewer | Cisco VLAN Monitoring

Herramienta desarrollada en Python para monitorizar automáticamente el estado de servicios de conectividad mediante el análisis de direcciones MAC aprendidas en switches Cisco.

El sistema consulta los switches mediante SSH, analiza las tablas MAC por puerto y VLAN, y envía el estado de cada servicio a NodePulse mediante su API HTTP.

Características
Conexión SSH a múltiples switches Cisco.
Consulta automática de tablas MAC.
Monitorización de servicios por puerto y VLAN.
Soporte para múltiples VLAN por servicio.
Agrupación de enlaces principales y de respaldo.
Integración con NodePulse mediante API REST.
Gestión de credenciales mediante variables de entorno.
Registro de eventos y errores.
Timeout global configurable.
Protección frente a falsos negativos cuando no se reconocen direcciones MAC.
Arquitectura

El funcionamiento general es:

El script carga las variables de entorno.

Lee los servicios definidos en servicios.json.

Establece una conexión SSH con cada switch.

Ejecuta el comando:

show mac address-table dynamic

Procesa las direcciones MAC aprendidas.

Compara las VLAN y los puertos configurados.

Determina el estado de cada servicio.

Envía los resultados a NodePulse mediante HTTP POST.

Cada switch se consulta una sola vez por ejecución, independientemente del número de servicios configurados.

Requisitos
Python 3.9 o superior.
Acceso SSH a los switches Cisco.
Usuario con permisos para consultar la tabla MAC.
Acceso HTTP a NodePulse.
Servicios previamente configurados en NodePulse.
Dependencias

El proyecto utiliza:

paramiko: conexiones SSH.
requests: comunicación HTTP.
python-dotenv: carga de variables de entorno.

Instalación:

pip install paramiko requests python-dotenv
Estructura del proyecto
MAC-Address-Viewer/
│
├── main.py
├── servicios.json
├── credenciales.env
├── README.md
└── .gitignore

main.py representa el archivo principal del script. Si tiene otro nombre, utiliza el correspondiente.

Importante: credenciales.env contiene información sensible y no debe subirse al repositorio.

Configuración
1. Variables de entorno

Crear un archivo llamado credenciales.env en el mismo directorio del script.

Ejemplo:

# NodePulse
NODE_URL=https://nodepulse.example.com
TOKEN_NODE=TU_TOKEN
 
# Credenciales SSH generales
SW_USER=usuario_ssh
SW_PASS=contraseña_ssh
 
# Direcciones IP de los switches
SW1_HOST=192.0.2.10
SW2_HOST=192.0.2.11
 
# Puertos SSH opcionales
SW1_SSH_PORT=22
SW2_SSH_PORT=22
 
# Timeout global
HARD_TIMEOUT=300

También es posible configurar credenciales individuales:

SW1_USER=usuario_switch_1
SW1_PASS=contraseña_switch_1
 
SW2_USER=usuario_switch_2
SW2_PASS=contraseña_switch_2

Las credenciales específicas tienen prioridad sobre las generales.

El script también admite un archivo .env y variables de entorno del sistema, que tienen prioridad sobre los archivos.

2. Configuración de servicios

Los servicios se definen en servicios.json.

Ejemplo:

{
  "SW1": [
    {
      "nombre": "CxC-CLIENTE-A",
      "puerto": "GigabitEthernet1/0/15",
      "vlan": 100
    },
    {
      "nombre": "CxC-CLIENTE-B",
      "puerto": "GigabitEthernet1/0/20",
      "vlan": [200, 201, 202]
    }
  ],
  "SW2": [
    {
      "nombre": "CxC-CLIENTE-C",
      "puerto": "TenGigabitEthernet1/0/1",
      "vlan": 300
    }
  ]
}

Cada servicio contiene:

Campo	Descripción
nombre	Nombre del servicio registrado en NodePulse.
puerto	Interfaz física o lógica del switch.
vlan	VLAN o lista de VLAN que se deben monitorizar.
grupo	Identificador opcional para agrupar enlaces.

Los nombres de los switches (SW1, SW2, etc.) deben coincidir con los prefijos de las variables de entorno.

Monitorización de enlaces principal y respaldo

El sistema permite agrupar servicios mediante el atributo grupo.

Esto resulta útil cuando una conexión dispone de enlaces redundantes.

Ejemplo:

{
  "SW1": [
    {
      "nombre": "CxC-CLIENTE-A-PRINCIPAL",
      "puerto": "GigabitEthernet1/0/15",
      "vlan": 100,
      "grupo": "CLIENTE-A"
    },
    {
      "nombre": "CxC-CLIENTE-A-RESPALDO",
      "puerto": "GigabitEthernet1/0/16",
      "vlan": 100,
      "grupo": "CLIENTE-A"
    }
  ]
}

Cuando varios servicios pertenecen al mismo grupo, el sistema considera las direcciones MAC aprendidas en cualquiera de sus puertos.

Ejemplo de evaluación:

Puerto	MAC aprendida	Estado del grupo
Principal	Sí	UP
Respaldo	No	UP
Principal	No	UP
Respaldo	Sí	UP
Principal	No	DOWN
Respaldo	No	DOWN

Nota: La agrupación se realiza dentro de cada switch. Los servicios definidos en switches diferentes se evalúan por separado.

Lógica de monitorización

El estado de un servicio depende de las direcciones MAC aprendidas en las VLAN configuradas.

Estado UP
status = 1

Se considera operativo cuando al menos una de sus VLAN tiene una dirección MAC aprendida en los puertos evaluados.

Estado DOWN
status = 0

Se considera caído cuando ninguna de las VLAN configuradas tiene direcciones MAC aprendidas en esos puertos.

Ejemplo

Servicio con tres VLAN:

{
  "nombre": "CxC-CLIENTE-B",
  "puerto": "GigabitEthernet1/0/20",
  "vlan": [100, 200, 300]
}
VLAN	MAC detectada
100	Sí
200	No
300	No

Resultado:

CxC-CLIENTE-B: Gi1/0/20: 1/3 VLAN; en Gi1/0/20: 1

Estado enviado:

status = 1

El servicio permanece operativo porque al menos una VLAN presenta actividad MAC.

Importante: La ausencia de MAC aprendidas no demuestra necesariamente una caída física del enlace. El sistema monitoriza aprendizaje MAC, no el estado administrativo ni físico de la interfaz.

Integración con NodePulse

Los resultados se envían mediante una petición HTTP POST.

Endpoint
POST /api/push
 
Autenticación
Authorization: Bearer TOKEN_NODE
Ejemplo de petición
{
  "name": "CxC-CLIENTE-A",
  "status": 1,
  "message": "Gi1/0/15: 1/1 VLAN; en Gi1/0/15: 1"
}
Configuración requerida en NodePulse

Cada servicio debe:

Estar creado previamente.
Tener exactamente el mismo nombre que en servicios.json.
Estar habilitado.
Tener configurado:
poll_interval = 86400

El script considera correcta una respuesta HTTP 200.

Ejecución

Desde el directorio del proyecto:

python main.py
 

En Windows también puedes utilizar:

py main.py

El programa ejecutará automáticamente las consultas sobre todos los switches configurados.

Ejemplo de logs
2026-01-01 08:00:00 [INFO] CxC-CLIENTE-A: Gi1/0/15: 1/1 VLAN; en Gi1/0/15: 1
2026-01-01 08:00:01 [INFO] Push a NodePulse OK
2026-01-01 08:00:02 [WARNING] CxC-CLIENTE-B: Gi1/0/20: 0/3 VLAN; en Gi1/0/20: 0; sin MACs en ninguna VLAN

Los registros permiten identificar servicios operativos, servicios sin actividad MAC y errores de comunicación.

Códigos de salida
Código	Descripción
0	Todos los servicios revisados y notificados correctamente.
2	Configuración faltante o inválida.
3	Error de conexión SSH o tabla MAC no reconocida.
4	Error al enviar información a NodePulse.
5	Timeout global alcanzado.

Si se producen varios errores, el programa devuelve el código numéricamente mayor.

Gestión de errores

El sistema contempla diferentes situaciones.

Error SSH

Si no es posible conectarse a un switch, se registra el error y se devuelve el código 3.

Tabla MAC no reconocida

Si el comando no devuelve entradas MAC reconocibles, el sistema evita marcar todos los servicios como caídos.

Error de NodePulse

Si una petición falla, se registra el error y se continúa procesando los demás servicios.

Timeout global

El proceso dispone de un límite global configurable mediante:

HARD_TIMEOUT=300
 

Al alcanzar el límite, el proceso termina con código 5.

Seguridad

Se recomienda:

No almacenar credenciales directamente en el código.
Mantener los archivos de credenciales fuera del repositorio.
Utilizar cuentas SSH con los permisos mínimos necesarios.
Utilizar HTTPS para las comunicaciones con NodePulse.
Restringir el acceso a los switches mediante reglas de red.
Proteger los tokens de autenticación.
Archivo .gitignore

Configuración recomendada:

# Credenciales
.env
*.env
credenciales.env
 
# Docker
Dockerfile
docker-compose.yml
 
# Python
__pycache__/
*.pyc
.venv/
venv/
 
# Archivos temporales
*.log
 
Limitaciones
Diseñado para interpretar formatos habituales de tablas MAC de Cisco IOS.
No realiza comprobaciones ICMP ni pruebas de tráfico.
No consulta directamente el estado físico de las interfaces.
La evaluación depende de la presencia de direcciones MAC dinámicas.
La agrupación de enlaces se realiza dentro de cada switch.
La configuración de servicios se carga desde un archivo JSON local.
Casos de uso
Monitorización de crossconexiones (CxC).
Supervisión de servicios Ethernet.
Detección de ausencia de aprendizaje MAC.
Monitorización de VLAN de clientes.
Supervisión de enlaces redundantes.
Integración de switches Cisco con plataformas de monitorización.
Tecnologías
Python
Paramiko
Requests
Python Dotenv
Cisco IOS
SSH
JSON
API REST
