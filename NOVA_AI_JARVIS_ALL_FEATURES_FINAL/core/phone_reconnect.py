"""Select only the remembered authorized Android device; no network scanning."""
import ipaddress
import re

def endpoint(value):
    host,sep,port=str(value).strip().rpartition(":")
    try:
        ip=ipaddress.IPv4Address(host)
        if not sep or not port.isdecimal() or not 1<=int(port)<=65535:return ""
    except ValueError:
        return ""
    if not any(ip in ipaddress.ip_network(net) for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","100.64.0.0/10")):
        return ""
    return f"{ip}:{int(port)}"

def device_list(output):
    return list(dict.fromkeys(parts[0] for line in output.splitlines() if len(parts:=line.split())>=2 and parts[1]=="device"))

def parse_identity(output):
    lines=[line.strip() for line in output.splitlines() if re.fullmatch(r"[A-Za-z0-9._-]{3,128}",line.strip())]
    if len(lines)!=1 or lines[0].lower() in ("unknown","null","none","00000000","1234567890"):return ""
    return lines[0]

def service_name(serial):
    text=str(serial).strip().rstrip(".")
    suffix="._adb-tls-connect._tcp"
    if text.endswith(suffix):text=text[:-len(suffix)]
    return text if text.startswith("adb-") and re.fullmatch(r"[A-Za-z0-9._-]+",text) else ""

def service_matches(name,identity,remembered):
    name=service_name(name)
    return bool(name and ((remembered and name==service_name(remembered)) or (identity and name.startswith("adb-"+identity+"-"))))

def discovered_services(output):
    result=[]
    for line in output.splitlines():
        parts=line.split()
        if len(parts)!=3 or parts[1].rstrip(".")!="_adb-tls-connect._tcp":continue
        name=service_name(parts[0])
        address=endpoint(parts[2])
        if name and address:result.append((name,address))
    return list(dict.fromkeys(result))

def select_service(services,identity,remembered,old_endpoint=""):
    if not identity:return ""
    matches=list(dict.fromkeys(address for name,address in services if service_matches(name,identity,remembered)))
    if len(matches)==1:return matches[0]
    if old_endpoint in matches:return old_endpoint
    return ""

def serial_candidates(devices,saved,pending=""):
    # No unrelated device fallback once a phone is enrolled. The UI also
    # reads the hardware serial over an authorized ADB transport before mirroring.
    if pending and pending in devices:return [pending]
    if not saved.get("identity"):return []
    return list(dict.fromkeys(d for d in devices if d in (saved.get("serial"),saved.get("endpoint")) or service_matches(d,saved.get("identity"),saved.get("service"))))
