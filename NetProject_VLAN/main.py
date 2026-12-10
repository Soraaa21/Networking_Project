
import yaml
from pathlib import Path
from getpass import getpass
from concurrent.futures import ThreadPoolExecutor

from netmiko import ConnectHandler

from netmiko.exceptions import (
    NetmikoTimeoutException,
    NetmikoAuthenticationException
)

from crud_operation import (
    create_vlan,
    assign_port,
    show_vlans,
    show_ports,
    rename_vlan,
    change_port_vlan,
    delete_vlan,
    reset_port
)

path = Path(__file__).with_name("devices.yaml")

with open(path, "r") as file:
    devices = yaml.safe_load(file)["devices"]

ACCESS_PORTS = {
    "MT4": {"ether2", "ether3"},
    "MT5": {"ether3"},
    "MT6": {"ether2", "ether3"}
}


def execute_operation(
    device, choice, vlan_id, vlan_name, port, password
):

    device_name = device["name"]

    try:
        connection_details = {
            key: value
            for key, value in device.items()
            if key != "name"
        }

        connection_details["password"] = password
        connection_details["ssh_strict"] = True
        connection_details["system_host_keys"] = True

        with ConnectHandler(**connection_details) as connection:

            if choice == "1":
                result = create_vlan(
                    connection, vlan_id, vlan_name
                )

            elif choice == "2":
                result = assign_port(
                    connection, port, vlan_id
                )

            elif choice == "3":
                result = show_vlans(connection)

            elif choice == "4":
                result = show_ports(connection)

            elif choice == "5":
                result = rename_vlan(
                    connection, vlan_id, vlan_name
                )

            elif choice == "6":
                result = change_port_vlan(
                    connection, port, vlan_id
                )

            elif choice == "7":
                result = delete_vlan(
                    connection, vlan_id
                )

            elif choice == "8":
                result = reset_port(
                    connection, port
                )

            return (
                f"\n===== {device_name} =====\n"
                f"Operation completed successfully!\n\n"
                f"{result}"
            )

    except NetmikoTimeoutException:
        return f"{device_name}: Connection timed out."

    except NetmikoAuthenticationException:
        return f"{device_name}: Authentication failed."

    except Exception as error:
        return f"{device_name}: Error: {error}"


def main():

    while True:

        print("\n====================================")
        print("     VLANET MANAGEMENT SYSTEM")
        print("====================================")

        print("\nCREATE")
        print("1. Create VLAN")
        print("2. Assign Access Port")

        print("\nREAD")
        print("3. Show VLANs")
        print("4. Show Port Assignments")

        print("\nUPDATE")
        print("5. Rename VLAN")
        print("6. Change Port VLAN")

        print("\nDELETE")
        print("7. Delete VLAN")
        print("8. Reset Access Port")

        print("\n0. Exit")

        choice = input("\nEnter your choice: ")

        if choice == "0":
            print("Thank you for using VLANet!")
            break

        if choice not in [
            "1", "2", "3", "4",
            "5", "6", "7", "8"
        ]:
            print("Invalid choice.")
            continue

        print("\nSELECT DEVICE")

        for index, device in enumerate(devices, 1):
            print(
                f"{index}. {device['name']} "
                f"({device['host']})"
            )

        all_option = len(devices) + 1

        print(f"{all_option}. All Devices")

        selected = input("Select device: ")

        if selected == str(all_option):
            selected_devices = devices

        elif selected.isdigit() and (
            1 <= int(selected) <= len(devices)
        ):
            selected_devices = [
                devices[int(selected) - 1]
            ]

        else:
            print("Invalid device.")
            continue

        vlan_id = None
        vlan_name = None
        port = None

        if choice in ["1", "2", "5", "6", "7"]:

            try:
                vlan_id = int(
                    input("Enter VLAN ID (10, 20, 30): ")
                )

                if vlan_id not in [10, 20, 30]:
                    print("Invalid VLAN ID.")
                    continue

            except ValueError:
                print("Enter a valid number.")
                continue

        if choice in ["1", "5"]:
            vlan_name = input("Enter VLAN name: ")

        if choice in ["2", "6", "8"]:

            available_ports = sorted(
                set.intersection(
                    *[
                        ACCESS_PORTS[device["name"]]
                        for device in selected_devices
                    ]
                )
            )

            print("\nSELECT ACCESS PORT")

            for index, interface in enumerate(
                available_ports, 1
            ):
                print(f"{index}. {interface}")

            port_choice = input("Select interface: ")

            if port_choice.isdigit() and (
                1 <= int(port_choice) <= len(available_ports)
            ):
                port = available_ports[int(port_choice) - 1]

            else:
                print("Invalid interface.")
                continue

        if choice not in ["3", "4"]:

            confirm = input(
                "Apply configuration changes? (yes/no): "
            )

            if confirm.lower() != "yes":
                print("Operation cancelled.")
                continue

        passwords = {}

        for device in selected_devices:
            name = device["name"]

            passwords[name] = getpass(
                f"Enter password for {name}: "
            )

        with ThreadPoolExecutor(max_workers=3) as executor:

            futures = [
                executor.submit(
                    execute_operation,
                    device,
                    choice,
                    vlan_id,
                    vlan_name,
                    port,
                    passwords[device["name"]]
                )
                for device in selected_devices
            ]

            for future in futures:
                print(future.result())

        input("\nPress Enter to continue...")


if __name__ == "__main__":
    main()
