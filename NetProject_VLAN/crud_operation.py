
import re

BRIDGE = "bridge-vlanet"

ALLOWED_VLANS = [10, 20, 30]

ALLOWED_PORTS = ["ether2", "ether3"]

ACCESS_MODE = "admit-only-untagged-and-priority-tagged"

TRUNK_MODE = "admit-only-vlan-tagged"


def check_vlan(vlan_id):

    if vlan_id not in ALLOWED_VLANS:
        raise ValueError("Only VLAN 10, 20 and 30 are allowed.")


def check_port(port):

    if port not in ALLOWED_PORTS:
        raise ValueError("Invalid or protected interface.")


def check_name(name):

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name):
        raise ValueError("Invalid VLAN name.")


def run_command(connection, command):

    output = connection.send_command(
        command,
        read_timeout=30,
        cmd_verify=False
    )

    if re.search(
        r"(?im)^\s*(failure:|syntax error|bad command name|"
        r"expected end of command|no such item|input does not match)",
        output
    ):
        raise ValueError(output)

    return output


def read_value(connection, expression):

    command = (
        ':put ("VLANET_VALUE=" . '
        + expression
        + ')'
    )

    output = run_command(connection, command)

    match = re.search(
        r"(?m)^VLANET_VALUE=(.*)$",
        output
    )

    if not match:
        raise ValueError("Unable to verify configuration: " + output)

    return match.group(1).strip()


def apply_config(connection, command):

    script = (
        ':do { ' + command +
        '; :put "VLANET_OK" } '
        'on-error={ :put "VLANET_ERROR" }'
    )

    output = run_command(connection, script)

    if not re.search(r"(?m)^VLANET_OK\s*$", output):
        raise ValueError("Configuration failed: " + output)

    return output


def ensure_bridge(connection):

    count = read_value(
        connection,
        f'[:len [/interface bridge find where name="{BRIDGE}"]]'
    )

    if count != "1":
        raise ValueError("Configure bridge-vlanet first.")

    filtering = read_value(
        connection,
        f'[/interface bridge get [find where name="{BRIDGE}"] '
        'vlan-filtering]'
    )

    if filtering not in ["yes", "true"]:
        raise ValueError("Bridge VLAN filtering is not enabled.")


def get_vlans(connection):

    ensure_bridge(connection)

    command = (
        ':foreach r in=[/interface bridge vlan find where '
        f'bridge="{BRIDGE}" and dynamic=no] do={{ '
        ':put ("VLANET_ROW|" . $r . "|" . '
        '[:tostr [/interface bridge vlan get $r vlan-ids]] '
        '. "|" . [/interface bridge vlan get $r comment]) '
        '}; :put "VLANET_END"'
    )

    output = run_command(connection, command)

    if not re.search(r"(?m)^VLANET_END\s*$", output):
        raise ValueError("Unable to read bridge VLAN database.")

    vlans = {}

    for line in output.splitlines():

        if not line.startswith("VLANET_ROW|"):
            continue

        _, row_id, vlan_ids, name = line.split("|", 3)

        if not re.fullmatch(r"\*[0-9A-Fa-f]+", row_id):
            raise ValueError("Invalid VLAN entry ID.")

        if not re.fullmatch(r"\d+", vlan_ids):
            raise ValueError("Use one VLAN ID per static VLAN entry.")

        vlan_id = int(vlan_ids)

        if vlan_id in vlans:
            raise ValueError("Duplicate VLAN entry detected.")

        vlans[vlan_id] = {
            "id": row_id,
            "name": name.strip()
        }

    return vlans


def get_trunks(connection):

    trunks = []

    for port in ["ether1", "ether2"]:

        query = (
            f'[find where bridge="{BRIDGE}" '
            f'and interface="{port}"]'
        )

        count = read_value(
            connection,
            f'[:len [/interface bridge port {query[1:-1]}]]'
        )

        if count != "1":
            continue

        mode = read_value(
            connection,
            f'[/interface bridge port get {query} frame-types]'
        )

        if mode == TRUNK_MODE:
            trunks.append(port)

    if not trunks:
        raise ValueError("No configured trunk ports found.")

    return ",".join(trunks)


def get_port_vlan(connection, port):

    check_port(port)
    ensure_bridge(connection)

    query = (
        f'[find where bridge="{BRIDGE}" '
        f'and interface="{port}"]'
    )

    count = read_value(
        connection,
        f'[:len [/interface bridge port {query[1:-1]}]]'
    )

    if count != "1":
        raise ValueError("Access port is not part of the bridge.")

    mode = read_value(
        connection,
        f'[/interface bridge port get {query} frame-types]'
    )

    if mode != ACCESS_MODE:
        raise ValueError("Cannot modify trunk or protected ports.")

    pvid = read_value(
        connection,
        f'[/interface bridge port get {query} pvid]'
    )

    return int(pvid)


def show_vlans(connection):

    ensure_bridge(connection)

    return run_command(
        connection,
        f'/interface bridge vlan print detail '
        f'without-paging where bridge="{BRIDGE}"'
    )


def show_ports(connection):

    ensure_bridge(connection)

    return run_command(
        connection,
        f'/interface bridge port print detail '
        f'without-paging where bridge="{BRIDGE}"'
    )


def create_vlan(connection, vlan_id, vlan_name):

    check_vlan(vlan_id)
    check_name(vlan_name)

    if vlan_id in get_vlans(connection):
        raise ValueError("VLAN already exists.")

    trunks = get_trunks(connection)

    command = (
        f'/interface bridge vlan add '
        f'bridge="{BRIDGE}" '
        f'vlan-ids={vlan_id} '
        f'tagged={trunks} '
        f'comment="{vlan_name}"'
    )

    apply_config(connection, command)

    if get_vlans(connection).get(
        vlan_id, {}
    ).get("name") != vlan_name:
        raise ValueError("VLAN creation verification failed.")

    return f"VLAN {vlan_id} ({vlan_name}) created.\n\n" + \
        show_vlans(connection)


def set_port_vlan(connection, port, vlan_id):

    get_port_vlan(connection, port)

    command = (
        f'/interface bridge port set '
        f'[find where bridge="{BRIDGE}" '
        f'and interface="{port}"] '
        f'pvid={vlan_id}'
    )

    apply_config(connection, command)

    if get_port_vlan(connection, port) != vlan_id:
        raise ValueError("Port assignment verification failed.")


def assign_port(connection, port, vlan_id):

    check_vlan(vlan_id)
    check_port(port)

    if vlan_id not in get_vlans(connection):
        raise ValueError("Create the VLAN first.")

    if get_port_vlan(connection, port) != 1:
        raise ValueError("Use Change Port VLAN instead.")

    set_port_vlan(connection, port, vlan_id)

    return f"{port} assigned to VLAN {vlan_id}.\n\n" + \
        show_ports(connection)


def rename_vlan(connection, vlan_id, new_name):

    check_vlan(vlan_id)
    check_name(new_name)

    vlans = get_vlans(connection)

    if vlan_id not in vlans:
        raise ValueError("VLAN does not exist.")

    row_id = vlans[vlan_id]["id"]

    command = (
        f'/interface bridge vlan set {row_id} '
        f'comment="{new_name}"'
    )

    apply_config(connection, command)

    if get_vlans(connection).get(
        vlan_id, {}
    ).get("name") != new_name:
        raise ValueError("VLAN rename verification failed.")

    return f"VLAN {vlan_id} renamed to {new_name}.\n\n" + \
        show_vlans(connection)


def change_port_vlan(connection, port, vlan_id):

    check_vlan(vlan_id)
    check_port(port)

    if vlan_id not in get_vlans(connection):
        raise ValueError("Target VLAN does not exist.")

    if get_port_vlan(connection, port) not in ALLOWED_VLANS:
        raise ValueError("Port is not assigned to a department VLAN.")

    set_port_vlan(connection, port, vlan_id)

    return f"{port} changed to VLAN {vlan_id}.\n\n" + \
        show_ports(connection)


def delete_vlan(connection, vlan_id):

    check_vlan(vlan_id)

    vlans = get_vlans(connection)

    if vlan_id not in vlans:
        raise ValueError("VLAN does not exist.")

    members = read_value(
        connection,
        '[:len [/interface bridge port find where '
        f'bridge="{BRIDGE}" and pvid={vlan_id}]]'
    )

    if members != "0":
        raise ValueError("Reset or move member ports first.")

    row_id = vlans[vlan_id]["id"]

    static_members = read_value(
        connection,
        f'[:len [/interface bridge vlan get {row_id} untagged]]'
    )

    if static_members != "0":
        raise ValueError("VLAN has manually configured untagged ports.")

    command = f"/interface bridge vlan remove {row_id}"

    apply_config(connection, command)

    if vlan_id in get_vlans(connection):
        raise ValueError("VLAN deletion verification failed.")

    return f"VLAN {vlan_id} deleted.\n\n" + \
        show_vlans(connection)


def reset_port(connection, port):

    check_port(port)

    if get_port_vlan(connection, port) not in [1, 10, 20, 30]:
        raise ValueError("Port is outside the lab VLANs.")

    set_port_vlan(connection, port, 1)

    return f"{port} reset to VLAN 1.\n\n" + \
        show_ports(connection)
