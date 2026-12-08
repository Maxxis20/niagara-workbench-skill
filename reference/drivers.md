# Drivers: Modbus TCP, BACnet/IP, MQTT

Niagara 4.15. Proven against a LoRaWAN network server on the LAN that serves the same sensor three ways (a
Modbus TCP map, a BACnet router with one device per sensor, ChirpStack-format JSON over MQTT): the three
readings agreed. Generator helpers in `scripts/nbog.py`; a driver network goes under `/Drivers`:
`nweb.py apply drivers.bog /Drivers`. Addresses and ids below are placeholders.

## Modbus TCP client (**proven**)

```python
net = doc.root.add(nbog.modbus_tcp_network())              # float order: high word first (ABCD) by default
dev = nbog.modbus_tcp_device(net, 'Meter1', '192.0.2.10', 502, unit=1)
nbog.modbus_point(dev, 'Temperature', 0, 'float', 'input', units='celsius')     # 0-based wire offset, FC4
nbog.modbus_point(dev, 'Count', 1000, 'int', 'holding')                         # FC3
```

- `floatByteOrder` / `longByteOrder` on the network: `order3210` = high word first (ABCD), `order1032` = low
  word first (CDAB). Wrong order shows as absurd values, not as a fault.
- Address = decimal wire offset (`FlexAddress` with `addressFormat` decimal); register type holding | input;
  data type integerType (unsigned 16) | signedInteger | floatType | longType | doubleType ...
- The device pings holding register 0; a server that refuses it shows the device `{down}` although points read.
  `health`, `status`, `socketStatus` of the device and `faultCause` of a point's `proxyExt` tell what is wrong.
  Action `forceRead` on a point's `proxyExt` reads at once.

## BACnet/IP client (**proven**)

```python
net = doc.root.add(nbog.bacnet_network(device_id=257001, routers=[(9999, '192.0.2.10', 47808)]))
dev = nbog.bacnet_device(net, 'Sensor01', 100001, network=9999, mac='01')
nbog.bacnet_point(dev, 'Temperature', 'analogInput:0', units='celsius')
```

- The station needs its own device instance (`device_id`): without one the local device is in fault ("Invalid
  Object ID") and nothing runs. The helper switches the IP port on (UDP 47808, first adapter).
- A device found by Who-Is needs no address. Here the station's Who-Is found nothing (replies to a broadcast did
  not pass the Workbench machine's host firewall), so the device is bound statically: a router entry (remote
  network, router IP and port) and the device's network number and MAC behind the router. A device on the
  station's own IP network: `mac=nbog.bacnet_ip_mac('192.0.2.20')`.
- Points read `presentValue` (property 85) by polling; COV is off unless `useCov` on the device.
- The discovery dialog of Workbench is not needed; a discovery job can also be run over BOX (untested in a
  generator).

## MQTT client (**proven**, broker without login)

```python
net = doc.root.add(nbog.mqtt_network())
dev = nbog.mqtt_device(net, 'Broker', '192.0.2.10', 1883, connection='Anonymous')
up = nbog.mqtt_subscribe(dev, 'Uplink', 'application/+/device/0011223344556677/event/up')   # whole JSON payload
```

- The broker's address, port and connection type sit on the device's `authenticator`
  (`abstractMqttDriver:GenericMqttAuthenticator`): Anonymous | AnonymousOverSSL | UserLoginOverSSL (no login
  without TLS). A login is not generated: set it on the station. A broker that wants TLS with its own
  certificate needs that certificate trusted by the station first (not done).
- After a load the client does not connect by itself: invoke `connect` on the device, then `subscribeAll`.
  `statusMessage` says "Connected."; `health` Ok.
- JSON payload: a string point takes the whole message; a `jsonToolkit:JsonPath` (`path` `$.object.temperature`)
  gets it on its `route` action and puts the value on its `out` (a string), linked on to a numeric writable's
  `in10`. The two links cross types: make them with `nweb.py link` (the station builds a ConversionLink with the
  right converter); a plain `baja:Link` between different types exists but its action fails.
- Uplinks arrive at the sensor's rate (every 10 min here): wait for one before judging.

## Not proven

Modbus TCP server (station as slave), BACnet export of station points, MQTT publish, writing to a device,
serial drivers, discovery from a generator.
