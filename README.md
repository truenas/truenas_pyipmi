# truenas_pyipmi

Python library that talks to the local BMC of a TrueNAS system. It reads the system event log, the sensors and the
LAN configuration, and it changes the few BMC settings that TrueNAS manages.

The library sends each request to the kernel through `/dev/ipmi0`. It does not run `ipmitool` or the FreeIPMI tools.
It uses only the Python standard library and runs only on Linux.

## Scope

The library sends requests, reads replies and decodes them into dataclasses. It does not connect to a BMC over the
network.

## Requirements

- Python 3.13 or later
- The `ipmi_devintf` kernel module and a driver for the BMC, such as `ipmi_si`
- Root, because only root can open `/dev/ipmi0`

## Layout

| Module or package | Contents |
|-------------------|----------|
| `truenas_pyipmi.constants` | ioctl numbers, network functions, commands and completion codes |
| `truenas_pyipmi.errors` | The errors that the library raises |
| `truenas_pyipmi.transport` | Open the device and send one request |
| `truenas_pyipmi.timestamps` | Convert the time of the BMC clock |
| `truenas_pyipmi.i2c` | Read and write the I2C devices that are behind the BMC |
| `truenas_pyipmi.sdr` | Sensor data records, which give the name, the type and the conversion factors of each sensor |
| `truenas_pyipmi.events` | Names and text for the sensor types and the event codes |
| `truenas_pyipmi.sel` | Read, refresh, decode and clear the system event log |
| `truenas_pyipmi.sensors` | Sensor readings, thresholds and states |
| `truenas_pyipmi.bmc` | BMC identity, chassis status and the identify light |
| `truenas_pyipmi.lan` | LAN channels, LAN configuration and the BMC user |

A package is added when its first module is added.

```
truenas_pyipmi/
    __init__.py
    py.typed
    constants.py
    errors.py
    transport.py
    timestamps.py        the clock of the BMC
    i2c.py               registers of the devices on the I2C buses
    sdr/
        __init__.py
        records.py       SensorRecord and the parser of the record bytes
        read.py          read the records from the BMC
        convert.py       raw byte to value and unit
    events/
        __init__.py
        codes.py         names of the sensor types, the event types and the offsets of events
        types.py         text of the sensor types
        generic.py       event text that is the same for each sensor type
        specific.py      event text that depends on the sensor type
        data.py          text for the two extra data bytes of an event
        text.py          event text from the two tables
    sel/
        __init__.py
        records.py       SelInfo, SelRecord and the parser of the record bytes
        read.py          read, refresh and clear the log
        decode.py        SelRecord to SelEvent
    sensors/
        __init__.py
        read.py          readings and thresholds
        state.py         nominal, warning or critical
    bmc/
        __init__.py
        chassis.py
        device.py
    lan/
        __init__.py
        channel.py       find the LAN channels and let users log in
        parameters.py    read and write one LAN parameter
        config.py        addresses, VLAN, authentication types and ARP
        user.py          password and state of a BMC user
tests/
    conftest.py          replays recorded BMC replies
    fixtures/            one file of recorded replies for each platform
    hardware/            read-only checks that run on a real system
debian/
```

## API

Each function that talks to the BMC takes an open file descriptor. The library keeps no state between calls, so the
caller keeps the records that it wants to use again.

### Transport

| Function | Result |
|----------|--------|
| `open_bmc(path="/dev/ipmi0")` | Context manager that gives a file descriptor |
| `send_command(fd, netfn, command, data=b"", *, timeout=10.0)` | `bytes` after the completion code |

`send_command` drops a late reply to an earlier request. Two threads must not use the same file descriptor at the
same time, because one thread could then take the reply of the other. Each thread opens its own.

### System event log

| Function | Result |
|----------|--------|
| `read_info(fd)` | `SelInfo` with the entry count, the free bytes, the times of the last changes and the overflow flag |
| `read_allocation(fd)` | `SelAllocation` with the number and the size of the allocation units |
| `read_records(fd, start=0)` | Iterator of `SelRecord` from the record ID `start` to the end of the log |
| `refresh_records(fd, records)` | `tuple[SelRecord, ...]` that brings an earlier result up to date |
| `decode_record(record, sensor_records)` | `SelEvent` with the time, the sensor, the direction, the text and the codes of the event |
| `clear_log(fd)` | `None` |

A BMC sends the log one record at a time, so a full read of a large log can take more than half a minute.
`refresh_records` first reads the last known record and the first record. It returns the same tuple when nothing
changed, and it reads only the new records when the log grew. It reads the full log again when the log was cleared or
when the last known record is gone.

`SelEvent` has the codes of the sensor type, the event type and the offset. Compare events with these codes and not
with the texts, because the texts can change. The `events` package has names for the codes.

```python
from truenas_pyipmi.events import EventType, PowerSupplyEvent, SensorType

failed = (
    event.sensor_type == SensorType.POWER_SUPPLY
    and event.event_type == EventType.SENSOR_SPECIFIC
    and event.offset == PowerSupplyEvent.FAILURE
)
```

The names of the offsets exist for processors, power supplies, power units, memory, firmware, cables, the system itself
and redundancy.

A BMC can write a record before its clock is set, so the order of the records comes from the log and not from the
times.

### Sensors

| Function | Result |
|----------|--------|
| `sdr.read_records(fd)` | `tuple[SensorRecord, ...]` |
| `sensors.read_thresholds(fd, sensor_records)` | `Mapping[int, Thresholds]` by record ID |
| `sensors.read_sensors(fd, sensor_records)` | `tuple[SensorReading, ...]` |

`SensorReading` has the reading as a `float`, or `None` when the sensor gives no number. It also has the unit, the
state, the active events and one status bit for each event. The status is `None` when the sensor has no reading at all.
`reading.has_event(offset)` tells if an event is active. For a sensor with thresholds the offset is a `ThresholdStatus`.
The sensor records and the thresholds seldom change, so the caller reads them one time and keeps them.

The state is nominal, warning or critical, or `None` when it is not known. A sensor that is past a non-critical
threshold is a warning. The specification does not give a state to the events of other sensors, so the tables in
`sensors/state.py` do this.

The library does not read a sensor that belongs to a controller other than the BMC. Such a sensor is in the result
without a reading.

### BMC and LAN

| Function | Result |
|----------|--------|
| `bmc.read_device(fd)` | `DeviceInfo` with the firmware version, the manufacturer number and the product number |
| `bmc.read_chassis(fd)` | `ChassisStatus` with the power state, the faults, the identify light and the front panel buttons |
| `bmc.set_identify(fd, enabled)` | `None` |
| `lan.read_channels(fd)` | `tuple[int, ...]` |
| `lan.read_config(fd, channel)` | `LanConfig` with the addresses, the gateways and the VLAN |
| `lan.write_config(fd, channel, address, vlan_id)` | `None`. An `address` of `None` turns DHCP on, and a `vlan_id` of `None` turns the VLAN off |
| `lan.enable_access(fd, channel)` | `None` |
| `lan.write_auth_types(fd, channel)` | `None` |
| `lan.enable_arp(fd, channel)` | `None` |
| `lan.set_password(fd, user_id, password)` | `None` |
| `lan.enable_user(fd, user_id)` | `None` |

The state of the identify light and the front panel buttons are optional in the specification. The library gives `None`
when the BMC does not report them.

`lan.write_config` writes the VLAN first and then the address, and it leaves out each of the two that did not change. It
raises an error when the BMC refuses a value or does not store it in 40 seconds. A change of the VLAN can restart the
network of the BMC, and the function waits for this for at most the same time.

`lan.set_password` raises `ValueError` for a password that is empty, has more than 20 characters or has characters that
are not printable ASCII. No error of the library contains the password.

### I2C devices

Some boards have devices behind the BMC, such as LED controllers. The addresses are different for each board and are not
part of the library.

| Function | Result |
|----------|--------|
| `i2c.transfer(fd, bus, address, data=b"", *, read_count=0, timeout=10.0)` | `bytes` that the device sent |
| `i2c.read_register(fd, bus, address, register)` | `int` |
| `i2c.write_register(fd, bus, address, register, value)` | `None` |
| `i2c.store_register(fd, bus, address, register, value)` | `None` when the device gives the new value back |

### Errors

| Error | Meaning |
|-------|---------|
| `IpmiError` | Base class of the errors below |
| `CompletionError` | The BMC refused the request. `code` has the completion code |
| `BmcTimeoutError` | The BMC did not reply in time |
| `ReplyError` | The reply is too short or has data that is not valid |

An `OSError` from the kernel goes to the caller unchanged. This includes `FileNotFoundError` when the system has no
BMC.

## Usage

```python
from truenas_pyipmi import sdr, sel, sensors
from truenas_pyipmi.transport import open_bmc

with open_bmc() as fd:
    sensor_records = sdr.read_records(fd)
    log = tuple(sel.read_records(fd))

    for reading in sensors.read_sensors(fd, sensor_records):
        print(reading.name, reading.value, reading.unit, reading.state)

    # Some minutes later
    log = sel.refresh_records(fd, log)
    for record in log[-10:]:
        print(sel.decode_record(record, sensor_records))
```

## BMC behavior that the library handles

- A BMC gives a reservation to only one program at a time, and a read of a sensor record in parts needs one. The library
  reads each record in one request, which needs no reservation. It reads a record in parts only when the BMC cannot send
  the entire record.
- A BMC gives an error for a sensor that is not installed, such as an empty DIMM slot. The library returns a reading
  with no value.
- A BMC reports 65535 free bytes in the log when it has that many or more.
- A BMC can overwrite the oldest records of a full log. The number of entries then stays the same when a new record
  arrives.
- An event in the log can come from a controller other than the BMC, and this controller can use the same sensor numbers.
  The library gives such an event the name of a sensor only when the sensor belongs to the same controller.
- A BMC can restart its network after a change of the VLAN, and it then reports zeros for its IP address. The library
  waits until this ends before it writes an address.
- A BMC that is busy or does not answer cannot tell if it has a channel, a LAN value or a threshold. The library raises
  an error then and does not leave it out of the result.
- Bit 15 of the state of a sensor is reserved, and some BMCs set it. The library ignores it.
- The battery sensor of an M30 and an R20 sets bits that have no meaning. The library drops the bits that are not in the
  record of the sensor and not in the specification.

## Checks

```sh
ruff check
ruff format --check
mypy
mypy --platform linux
pytest
```

The tests replay recorded replies and need no BMC. `tests/hardware/compare_freeipmi.py` runs as root on a real system
with FreeIPMI. It compares the BMC identity, the chassis status, the LAN configuration, the sensors and the log
with the output of the FreeIPMI tools, and it only sends read commands to the BMC.

## License

LGPL-3.0-or-later. See `LICENSE`.
