#!/usr/bin/python
# -*- coding: utf-8 -*-
import asyncio
import binascii
from collections import namedtuple
from datetime import datetime
import json
import aiohttp
import paho.mqtt.publish as publish
import sys
import logging
import os
import signal

import Xiaomi_Scale_Body_Metrics

DEFAULT_DEBUG_LEVEL = "INFO"
VERSION = os.environ.get("ADDON_VERSION", "dev")
SUPERVISOR_WS_URL = "ws://supervisor/core/websocket"
RETRIES_BEFORE_ERROR = 30  # 5 minutes; a restart of Home Assistant Core takes less



# User Config
class USER:
    def __init__(self, name, gt, lt, sex, height, dob):
        self.NAME, self.GT, self.LT, self.SEX, self.HEIGHT, self.DOB


def customUserDecoder(userDict):
    return namedtuple('USER', userDict.keys())(*userDict.values())

def MQTT_discovery():
    """Published MQTT Discovery information if enabled in options.json"""
    for MQTTUser in (USERS):
        message = '{"name": "' + MQTTUser.NAME + ' Weight",'
        message+= '"state_topic": "' + MQTT_PREFIX + '/' + MQTTUser.NAME + '/weight",'
        message+= '"value_template": "{{ value_json.weight }}",'
        message+= '"json_attributes_topic": "' + MQTT_PREFIX + '/' + MQTTUser.NAME + '/weight",'
        message+= '"icon": "mdi:scale-bathroom",'
        message+= '"state_class": "measurement"}'
        publish.single(
                        MQTT_DISCOVERY_PREFIX + '/sensor/' + MQTT_PREFIX + '/' + MQTTUser.NAME + '/config',
                        message,
                        retain=True,
                        hostname=MQTT_HOST,
                        port=MQTT_PORT,
                        auth={'username':MQTT_USERNAME, 'password':MQTT_PASSWORD},
                        tls=MQTT_TLS
                    )
    logging.info(f"MQTT Discovery Setup Completed...")

def check_weight(user, weight):
    return weight >= user.GT and weight < user.LT

def user_problem(user):
    """What is wrong with the options of a user, None if they can be used"""
    if user.SEX.lower() not in ('male', 'female'):
        return "SEX has to be male or female"
    try:
        GetAge(user.DOB)
    except ValueError:
        return "DOB has to be a date like 1990-12-31"

def GetAge(d1):
    d1 = datetime.strptime(d1, "%Y-%m-%d")
    d2 = datetime.strptime(datetime.today().strftime('%Y-%m-%d'),'%Y-%m-%d')
    return abs((d2 - d1).days)/365
    
def MQTT_publish(weight, unit, mitdatetime, hasImpedance, miimpedance):
    """Publishes weight data for the selected user"""
    if unit == "lbs": calcweight = round(weight * 0.4536, 2)
    if unit == "jin": calcweight = round(weight * 0.5, 2)
    if unit == "kg": calcweight = weight
    matcheduser = None
    for user in USERS:
        if(check_weight(user,weight)):
            matcheduser = user
            break
    if matcheduser is None:
        logging.error("Measurement dropped: no user with a matching range, check GT and LT")
        return
    height = matcheduser.HEIGHT
    age = GetAge(matcheduser.DOB)
    sex = matcheduser.SEX.lower()
    name = matcheduser.NAME

    message = '{'
    message += '"weight":' + "{:.2f}".format(weight)
    message += ',"weight_unit":"' + str(unit) + '"'
    hasMetrics = calcweight >= 10  # the formulas do not work below
    if hasMetrics:
        lib = Xiaomi_Scale_Body_Metrics.bodyMetrics(calcweight, height, age, sex, 0)
        message += ',"bmi":' + "{:.2f}".format(lib.getBMI())
        message += ',"basal_metabolism":' + "{:.2f}".format(lib.getBMR())
        message += ',"visceral_fat":' + "{:.2f}".format(lib.getVisceralFat())

    if hasMetrics and hasImpedance:
        lib = Xiaomi_Scale_Body_Metrics.bodyMetrics(calcweight, height, age, sex, int(miimpedance))
        bodyscale = ['Obese', 'Overweight', 'Thick-set', 'Lack-exercise', 'Balanced', 'Balanced-muscular', 'Skinny', 'Balanced-skinny', 'Skinny-muscular']
        message += ',"lean_body_mass":' + "{:.2f}".format(lib.getLBMCoefficient())
        message += ',"body_fat":' + "{:.2f}".format(lib.getFatPercentage())
        message += ',"water":' + "{:.2f}".format(lib.getWaterPercentage())
        message += ',"bone_mass":' + "{:.2f}".format(lib.getBoneMass())
        message += ',"muscle_mass":' + "{:.2f}".format(lib.getMuscleMass())
        message += ',"protein":' + "{:.2f}".format(lib.getProteinPercentage())
        message += ',"body_type":"' + str(bodyscale[lib.getBodyType()]) + '"'
        message += ',"metabolic_age":' + "{:.0f}".format(lib.getMetabolicAge())
        message += ',"impedance":' + "{:.0f}".format(int(miimpedance))

    message += ',"timestamp":"' + mitdatetime + '"'
    message += '}'
    try:
        logging.info(f"Publishing data to topic {MQTT_PREFIX + '/' + name + '/weight'}: {message}")
        publish.single(
            MQTT_PREFIX + '/' + name + '/weight',
            message,
            retain=MQTT_RETAIN,
            hostname=MQTT_HOST,
            port=MQTT_PORT,
            auth={'username':MQTT_USERNAME, 'password':MQTT_PASSWORD},
            tls=MQTT_TLS
        )
        logging.info(f"Data Published ...")
    except Exception as error:
        logging.error(f"Could not publish to MQTT: {error}")
        raise



# Configuraiton...
# Trying To Load Config From options.json (HA Add-On)
try:
    with open('/data/options.json') as json_file:
        sys.stdout.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - Loading Config From Add-On Options...\n")
        data = json.load(json_file)
        try:
            DEBUG_LEVEL = str(data["DEBUG_LEVEL"]).strip().upper()
            if DEBUG_LEVEL not in ('CRITICAL','ERROR','WARNING','INFO','DEBUG','NOTSET'):
                DEBUG_LEVEL = DEFAULT_DEBUG_LEVEL
                logging.basicConfig(format='%(asctime)s - (%(levelname)s) %(message)s', level=DEBUG_LEVEL, datefmt='%Y-%m-%d %H:%M:%S')
                logging.info(f"-------------------------------------")
                logging.info(f"Starting Xiaomi mi Scale v{VERSION}...")
                logging.info(f"Loading Config From Options.json...")
                logging.warning(f"Invalid logging level provided, defaulting to {DEBUG_LEVEL}...")
            else:
                logging.basicConfig(format='%(asctime)s - (%(levelname)s) %(message)s', level=DEBUG_LEVEL, datefmt='%Y-%m-%d %H:%M:%S')
                logging.info(f"-------------------------------------")
                logging.info(f"Starting Xiaomi mi Scale v{VERSION}...")
                logging.info(f"Loading Config From Options.json...")
                logging.info(f"Logging Level Set to {DEBUG_LEVEL}...")
            # Prevent bleak log flooding
            bleak_logger = logging.getLogger("bleak")
            bleak_logger.setLevel(logging.INFO)
        except:
            DEBUG_LEVEL = DEFAULT_DEBUG_LEVEL
            logging.basicConfig(format='%(asctime)s - (%(levelname)s) %(message)s', level=DEBUG_LEVEL, datefmt='%Y-%m-%d %H:%M:%S')
            logging.info(f"-------------------------------------")
            logging.info(f"Starting Xiaomi mi Scale v{VERSION}...")
            logging.info(f"Loading Config From Options.json...")
            logging.info(f"No Logging Level Provided, Defaulting to  {DEBUG_LEVEL}...")
            # Prevent bleak log flooding
            bleak_logger = logging.getLogger("bleak")
            bleak_logger.setLevel(logging.INFO)
            pass
        try:
            MISCALE_MAC = data["MISCALE_MAC"]
            logging.debug(f"MISCALE_MAC read from config: {MISCALE_MAC}")

        except:
            logging.error(f"MAC Address not provided...")
            raise
        try:
            MISCALE_VERSION = data["MISCALE_VERSION"]
            logging.info(f"MISCALE_VERSION option is deprecated and can safely be removed from config...")
        except:
            pass
        try:
            MQTT_USERNAME = data["MQTT_USERNAME"]
            logging.debug(f"MQTT_USERNAME read from config: {MQTT_USERNAME}")
        except:
            MQTT_USERNAME = "username"
            logging.debug(f"MQTT_USERNAME defaulted to: {MQTT_USERNAME}")
            pass
        try:
            MQTT_PASSWORD = data["MQTT_PASSWORD"]
            logging.debug(f"MQTT_PASSWORD read from config: ***")
        except:
            MQTT_PASSWORD = None
            logging.debug(f"MQTT_PASSWORD defaulted to: {MQTT_PASSWORD}")
            pass
        try:
            MQTT_HOST = data["MQTT_HOST"]
            logging.debug(f"MQTT_HOST read from config: {MQTT_HOST}")
        except:
            logging.error(f"MQTT Host not provided...")
            raise
        try:
            MQTT_RETAIN = data["MQTT_RETAIN"]
            logging.debug(f"MQTT_RETAIN read from config: {MQTT_RETAIN}")
        except:
            MQTT_RETAIN = True
            logging.debug(f"MQTT_RETAIN defaulted to: {MQTT_RETAIN}")
            pass
        try:
            MQTT_PORT = data["MQTT_PORT"]
            logging.debug(f"MQTT_PORT read from config: {MQTT_PORT}")
            if(type(MQTT_PORT) != int):
                logging.warning(f"Converting MQTT_PORT to integer...")
                MQTT_PORT = int(MQTT_PORT)
        except:
            MQTT_PORT = 1883
            logging.debug(f"MQTT_PORT defaulted to: {MQTT_PORT}")
            pass
        try:
            MQTT_TLS_CACERTS = data["MQTT_TLS_CACERTS"]
            logging.debug(f"MQTT_TLS_CACERTS read from config: {MQTT_TLS_CACERTS}")
        except:
            MQTT_TLS_CACERTS = None
            logging.debug(f"MQTT_TLS_CACERTS defaulted to: {MQTT_TLS_CACERTS}")
            pass
        try:
            MQTT_TLS_INSECURE = data["MQTT_TLS_INSECURE"]
            logging.debug(f"MQTT_TLS_INSECURE read from config: {MQTT_TLS_INSECURE}")
        except:
            MQTT_TLS_INSECURE = None
            logging.debug(f"MQTT_TLS_INSECURE defaulted to: {MQTT_TLS_INSECURE}")
            pass
        try:
            MQTT_PREFIX = data["MQTT_PREFIX"]
            logging.debug(f"MQTT_PREFIX read from config: {MQTT_PREFIX}")
        except:
            MQTT_PREFIX = "miscale"
            logging.debug(f"MQTT_PREFIX defaulted to: {MQTT_PREFIX}")
            pass
        try:
            TIME_INTERVAL = data["TIME_INTERVAL"]
            logging.info(f"TIME_INTERVAL option is deprecated and can safely be removed from config...")
        except:
            pass
        try:
            MQTT_DISCOVERY = data["MQTT_DISCOVERY"]
            logging.debug(f"MQTT_DISCOVERY read from config: {MQTT_DISCOVERY}")
        except:
            MQTT_DISCOVERY = True
            logging.debug(f"MQTT_DISCOVERY defaulted to: {MQTT_DISCOVERY}")
            pass
        try:
            MQTT_DISCOVERY_PREFIX = data["MQTT_DISCOVERY_PREFIX"]
            logging.debug(f"MQTT_DISCOVERY_PREFIX read from config: {MQTT_DISCOVERY_PREFIX}")
        except:
            if MQTT_DISCOVERY:
                logging.warning(f"MQTT Discovery enabled but no MQTT Prefix provided, defaulting to 'homeassistant'...")
                MQTT_DISCOVERY_PREFIX = "homeassistant"
            pass
        try:
            data["HCI_DEV"]
            logging.info("HCI_DEV option is deprecated and ignored when using Home Assistant Bluetooth proxy...")
        except:
            pass
        try:
            data["BLUEPY_PASSIVE_SCAN"]
            logging.info("BLUEPY_PASSIVE_SCAN option is deprecated and ignored when using Home Assistant Bluetooth proxy...")
        except:
            pass

        if MQTT_TLS_CACERTS in [None, '', 'Path to CA Cert File']:
            MQTT_TLS = None
        else:
            MQTT_TLS = {'ca_certs':MQTT_TLS_CACERTS, 'insecure':MQTT_TLS_INSECURE}

        USERS = []
        for user in data["USERS"]:    
            try:
                user = json.dumps(user)
                user = json.loads(user, object_hook=customUserDecoder)
                if user.GT > user.LT:
                    raise ValueError("GT can not be larger than LT - user {user.Name}")  
                problem = user_problem(user)
                if problem:
                    logging.error(f"User {user.NAME} is ignored: {problem}")
                    continue
                USERS.append(user)
            except:
                logging.error(f"{sys.exc_info()[1]}")
                raise
        OLD_MEASURE = None
        logging.info(f"Config Loaded...")

# Failed to open options.json
except FileNotFoundError as error:
    DEBUG_LEVEL = DEFAULT_DEBUG_LEVEL
    logging.basicConfig(format='%(asctime)s - (%(levelname)s) %(message)s', level=DEBUG_LEVEL, datefmt='%Y-%m-%d %H:%M:%S')
    logging.info(f"-------------------------------------")
    logging.info(f"Starting Xiaomi mi Scale v{VERSION}...")
    logging.info(f"Loading Config From Options.json...")
    logging.error(f"options.json file missing... {error}")
    # Prevent bleak log flooding
    bleak_logger = logging.getLogger("bleak")
    bleak_logger.setLevel(logging.INFO)
    raise


async def main(MISCALE_MAC):
    global OLD_MEASURE
    # The Supervisor stops the app with SIGTERM: cancel the task, so the websocket is closed and the exit code is 0
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, asyncio.current_task().cancel)
    supervisor_token = os.environ.get("SUPERVISOR_TOKEN")
    if not supervisor_token:
        raise RuntimeError("SUPERVISOR_TOKEN is missing; cannot connect to Home Assistant Bluetooth proxy websocket")

    failed_attempts = 0
    while True:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.ws_connect(SUPERVISOR_WS_URL, heartbeat=30) as websocket:
                    hello = await websocket.receive_json()
                    if hello.get("type") != "auth_required":
                        raise RuntimeError(f"Unexpected websocket auth handshake: {hello}")

                    await websocket.send_json({"type": "auth", "access_token": supervisor_token})
                    auth_result = await websocket.receive_json()
                    if auth_result.get("type") != "auth_ok":
                        raise RuntimeError(f"Websocket authentication failed: {auth_result}")

                    subscription_id = 1
                    await websocket.send_json(
                        {"id": subscription_id, "type": "bluetooth/subscribe_advertisements"}
                    )

                    while True:
                        message = await websocket.receive_json()
                        if message.get("id") == subscription_id and message.get("success") is False:
                            raise RuntimeError(f"Unable to subscribe to bluetooth advertisements: {message}")
                        if message.get("type") != "event":
                            continue
                        failed_attempts = 0
                        event = message.get("event", {})
                        for advert in event.get("add", []):
                            address = advert.get("address", "").lower()
                            if address != MISCALE_MAC:
                                continue
                            logging.debug(f"miscale found, with advertising_data: {advert}")
                            service_data = advert.get("service_data", {})
                            try:
                                ### Xiaomi V2 Scale ###
                                data = service_data['0000181b-0000-1000-8000-00805f9b34fb']
                                logging.debug(f"miscale v2 found (service data: 0000181b-0000-1000-8000-00805f9b34fb)")
                                data = "1b18" + data  # Remnant from previous code. Needs to be cleaned in the future
                                data2 = bytes.fromhex(data[4:])
                                ctrlByte1 = data2[1]
                                isStabilized = ctrlByte1 & (1<<5)
                                hasImpedance = ctrlByte1 & (1<<1)
                                measunit = data[4:6]
                                measured = int((data[28:30] + data[26:28]), 16) * 0.01
                                unit = ''
                                if measunit == "03": unit = 'lbs'
                                if measunit == "02": unit = 'kg' ; measured = measured / 2
                                miimpedance = str(int((data[24:26] + data[22:24]), 16))
                                if unit and isStabilized:
                                    if OLD_MEASURE != round(measured, 2) + int(miimpedance):
                                        OLD_MEASURE = round(measured, 2) + int(miimpedance)
                                        MQTT_publish(round(measured, 2), unit, str(datetime.now().strftime('%Y-%m-%dT%H:%M:%S+00:00')), hasImpedance, miimpedance)
                            except (Exception, SystemExit) as error:  # the body metrics call exit() on impossible values
                                if '0000181b-0000-1000-8000-00805f9b34fb' in (service_data or {}):
                                    logging.error(f"Measurement dropped: {error!r}")
                            try:
                                ### Xiaomi V1 Scale ###
                                data = service_data['0000181d-0000-1000-8000-00805f9b34fb']
                                logging.debug(f"miscale v1 found (service data: 0000181d-0000-1000-8000-00805f9b34fb)")
                                data = "1d18" + data # Remnant from previous code. Needs to be cleaned in the future
                                measunit = data[4:6]
                                measured = int((data[8:10] + data[6:8]), 16) * 0.01
                                unit = ''
                                if measunit.startswith(('03', 'a3')): unit = 'lbs'
                                if measunit.startswith(('12', 'b2')): unit = 'jin'
                                if measunit.startswith(('22', 'a2')): unit = 'kg' ; measured = measured / 2
                                if unit:
                                    if OLD_MEASURE != round(measured, 2):
                                        OLD_MEASURE = round(measured, 2)
                                        MQTT_publish(round(measured, 2), unit, str(datetime.now().strftime('%Y-%m-%dT%H:%M:%S+00:00')), "", "")
                            except (Exception, SystemExit) as error:  # the body metrics call exit() on impossible values
                                if '0000181d-0000-1000-8000-00805f9b34fb' in (service_data or {}):
                                    logging.error(f"Measurement dropped: {error!r}")
        except Exception as error:
            # Home Assistant Core closes the websocket on every restart; only an outage that lasts is an error
            failed_attempts += 1
            level = logging.WARNING if failed_attempts <= RETRIES_BEFORE_ERROR else logging.ERROR
            logging.log(level, f"Bluetooth proxy connection failed, retrying in 10 seconds: {error}")
            await asyncio.sleep(10)

        
if __name__ == "__main__":
    if MQTT_DISCOVERY:
        MQTT_discovery()
    logging.info(f"-------------------------------------")
    logging.info(f"Initialization completed, step on scale to wake it up and get a weight value sent... Make sure the scale is within reach...")
    try:
        asyncio.run(main(MISCALE_MAC.lower()))
    except asyncio.CancelledError:
        logging.info("Stopped by the Supervisor")
    except Exception as error:
        logging.error(f"Unable to connect to Bluetooth: {error}")
        pass
