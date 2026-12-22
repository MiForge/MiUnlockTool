from migate.secure import send
from miunlock.commands import get_device_token, get_product
from miunlock.system import console, GREEN, ORANGE, RED, WHITE
import random
import hashlib
import io
import subprocess
import time
from pathlib import Path

SID = "miui_unlocktool_client"
KEY = b"2tBeoEyJTunmWUGq7bQH2Abn0k2NhhurOaqBfyxCuLVgn4AVj7swcawe53uDUno"
IV = b"0102030405060708"
UA = "XiaomiPCSuite"


def _call(path, params, domain, service, encrypt=True):
    return send(path, {**params, "sid": SID}, domain, service["servicedata"]["ssecurity"], service["cookies"], KEY, UA, IV, encrypt)


def _get_nonce(domain, service):
    r = "".join(random.choices("abcdefghijklmnopqrstuvwxyz", k=16))
    resp = _call("/api/v2/nonce", {"r": r}, domain, service)
    if "error" in resp:
        console.print(f"\n[{RED}]{resp['error']}[/]\n")
        return None
    if resp["code"] != 0:
        console.print(f"\n[{RED}]{resp}[/]\n")
        return None
    return resp["nonce"]


def unlock_device(domain, service, fastboot_cmd):

    cookies = service["cookies"]
    deviceId = service["servicedata"]["deviceId"]

    nonce = _get_nonce(domain, service)
    if not nonce:
        return

    console.print(f"\n[{GREEN}][[/] [{ORANGE}]Ensure your Xiaomi device is in fastboot mode[/] [{GREEN}]] < [/]\n")

    product = get_product(fastboot_cmd)
    if isinstance(product, dict) and "error" in product:
        console.print(f"\n[{RED}]{product['error']}[/]\n")
        return

    console.print(f"\n[{GREEN}]Device Codename: {product}[/]\n")

    clear = _call("/api/v2/unlock/device/clear", {"appId": "1", "data": {"product": product}, "nonce": nonce}, domain, service)
    if "error" in clear:
        console.print(f"\n[{RED}]{clear['error']}[/]\n")
        return
    if clear["code"] != 0:
        console.print(f"\n[{RED}]{clear}[/]\n")
        return

    console.print(f"\n[{ORANGE}]notice: {clear['notice']}[/]\n")
    if clear["cleanOrNot"] == 1:
        console.print(f"\n[{RED}]The device will clear user data when unlocked[/]\n")
    else:
        console.print(f"\n[{GREEN}]Unlocking this device will not erase user data[/]\n")

    console.input(f"\n[{WHITE}]Press 'Enter' to continue — unlock(encryptData)[/]")

    device_token = get_device_token(fastboot_cmd)
    if isinstance(device_token, dict) and "error" in device_token:
        console.print(f"\n[{RED}]{device_token['error']}[/]\n")
        return

    data = {
        "clientId": "2",
        "clientVersion": "7.6.727.43",
        "deviceInfo": {"boardVersion": "", "deviceName": "", "product": product, "socId": ""},
        "deviceToken": device_token,
        "language": "en",
        "operate": "unlock",
        "pcId": hashlib.md5(deviceId.encode()).hexdigest(),
        "region": "",
        "uid": cookies.get("userId"),
    }

    # /api/v2/nonce is single-use: the `clear` call above already consumed the
    # nonce we fetched, so reusing it here makes the server answer
    # 10005 "Invalid nonce param". Request a fresh one before unlocking.
    nonce = _get_nonce(domain, service)
    if not nonce:
        return

    unlock_result = _call("/api/v3/ahaUnlock", {"appId": "1", "data": data, "nonce": nonce}, domain, service)
    if "error" in unlock_result:
        console.print(f"\n[{RED}]{unlock_result['error']}[/]\n")
        return
    if unlock_result["code"] != 0:
        if "descEN" in unlock_result:
            console.print(f"\n[{ORANGE}]code: {unlock_result['code']}\ndescription: {unlock_result['descEN']}[/]\n")
        else:
            console.print(f"\n[{ORANGE}]{unlock_result}[/]\n")
        return

    ed = io.BytesIO(bytes.fromhex(unlock_result["encryptData"]))
    filename = Path.home() / f"{int(time.time())}encryptData"
    with open(filename, "wb") as edfile:
        edfile.write(ed.getvalue())

    try:
        subprocess.run([fastboot_cmd, "stage", filename], check=True, capture_output=True, text=True)
        subprocess.run([fastboot_cmd, "oem", "unlock"], check=True, capture_output=True, text=True)
        console.print(f"\n[{GREEN}]Unlock successful[/]\n")
    except subprocess.CalledProcessError as e:
        console.print(f"\n[{RED}]{e.stderr}[/]\n")
    finally:
        if filename.exists():
            filename.unlink()
