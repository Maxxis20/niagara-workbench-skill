# Drivers: Modbus TCP, BACnet/IP, MQTT (subscribe and publish)

Niagara 4.15. Proven against a LoRaWAN network server on the LAN that serves the same sensor three ways (a
Modbus TCP map, a BACnet router with one device per sensor, ChirpStack-format JSON over MQTT): the three
readings agreed. Generator helpers in `scripts/nbog.py`; a driver network goes under `/Drivers`:
`nweb.py apply drivers.bog /Drivers`. Addresses and ids below are placeholders.

**All drivers: a proxy point is polled only while something subscribes to it** (a Px page or wire sheet showing
it, a link out of it into running logic, a history). Right after a load a point nobody watches stays at
`0.0 {stale}`, and `points` / `read` show that stale value. `invoke <point>/proxyExt forceRead` reads it once;
for a lasting reading, link it on or show it. (bench run 5)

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
- **After the load, bind the router entry to the IP port on the running station** (bench run 5): the entry from
  the BOG loads with `portId` -1, the device stays `{down}` (`TransactionTimeoutException`). Then
  `nweb.py set <net>/bacnetComm/network/routerTable/dnet<N>/portId 1` and, some seconds later, `invoke <device>
  ping` (a ping right after the change is lost). Writing `portId` 1 into the BOG does not work: the station drops
  the whole entry. Put both steps in a post-load script; again after every reload of the network.
- **proven** (4.15) **The station's BACnet/IP socket hangs on an adapter index.** The IP port's link
  (`<net>/bacnetComm/network/ipPort/link`) has `adapter`, `adapterId`, `ipAddress` as dynamic enums over the
  adapters Windows lists, refreshed every `adapterPollInterval` (30 s); a generated network takes index 0. On the
  bench a "WAN Miniport (Network Monitor)" appeared as index 0 overnight (no restart): the link then sat on
  `0.0.0.0`, Windows had **no UDP 47808 socket** (`netstat -ano -p udp`), every device timed out
  (`TransactionTimeoutException`, ping-fail alarm), and the station dropped the static router entry (added again,
  it was dropped within seconds). Fix on the running station: `set <link>/adapter '<n>@{...}'` with the ordinal of
  the real adapter (read the range with `read <link>`), then add the router entry again, `portId` 1, `ping`.
  After a load, and when a BACnet device goes down: `read <link>` must show the machine's address in `ipAddress`,
  and `netstat` the socket.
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
- JSON with arrays, or several messages that must agree (an area, a date, a flag, 24 numbers): rather than one
  JsonPath per value, link the string point into a Program's `baja:StatusString` input and parse it there
  (`blocks.md`, "A Program with its own clock"). **untested**: a retained message arriving after `subscribeAll`, a 1 to 2 KB payload
  in a string point, `nbog.link_ext` from a plant BOG to an MQTT point of a BOG applied before it (and what an
  apply does when that point is not there).

## MQTT publish (**proven**, broker without login)

A publish point is a writable point under the broker device with a publish proxy extension; its value goes to the
topic as plain text (`23.25`, `true`, a string as it is).

```python
net = doc.root.add(nbog.mqtt_network())
nbog.mqtt_tuning_policy(net, 'Every10s', max_write_s=10)                 # optional: send again every 10 s
dev = nbog.mqtt_device(net, 'Broker', '192.0.2.10', 1883)
nbog.mqtt_publish(dev, 'PubTemp', 'site/ahu1/temp', retained=False)      # on change, QoS 0
nbog.mqtt_publish(dev, 'PubAlarm', 'site/ahu1/alarm', kind='boolean', qos=1, retained=True)
nbog.mqtt_publish(dev, 'PubEvery', 'site/ahu1/temp10s', policy='Every10s', retained=False)
nbog.mqtt_publish(dev, 'PubLocal', 'site/ahu1/sp', local_point='station:|slot:/AHU1/Sp')   # no link needed
doc.root.add(nbog.json_schema('Json', [('temp', 'station:|slot:/AHU1/Temp'), nbog.json_string('site', 'ahu1'),
                                       nbog.json_unix_time('ts')], precision=2))   # link its output into a string publish point
```

- Types `abstractMqttDriver:Mqtt{Numeric,Boolean,Enum,String}ObjectPublishExt` on a `control:*Writable`. Slots:
  `topic`, `qoS` (FireAndForget | AtLeastOnce | ExactlyOnce), `retained` (**default true**),
  `publishMessageOnChange` (default true), `tuningPolicyName`, `localPoint` + `localPointSlot`; action `publish`.
- Feed the point by a link into `in10` (`nweb.py link` after the apply) or by `local_point=`: the helper also sets
  `localPointSlot` `1@{na=0,out=1}`; with `localPoint` alone `0.0` is published.
- Periodic publish: a tuning policy in the network's `tuningPolicies` with `maxWriteTime`, named in the extension;
  it works only with `publishMessageOnChange` true (false: automatic writes fault "Write fault: Could not publish.",
  only the `publish` action sends).
- JSON: `JsonSchema` > `JsonSchemaObject` > bound / string / unix-time properties (a property right under the schema:
  "Illegal child"); its `output` is the text, about 2 s after a change: `{"temp":23.25,"site":"ahu1","ts":...}`.
  `precision=2` writes 21.0 as `21`. The object's own name is not in the output.
- `invoke <device> connect` after the apply: at connect every publish point sends what it holds, `0.0` and
  `(null)` included, so link first and connect last.
- Retained messages outlive the network and the station: clear one with `mosquitto_pub -r -n -t <topic>`.

## Not proven

Modbus TCP server (station as slave), BACnet export of station points, MQTT enum publish, QoS 2, last will, a broker
with login or TLS, writing to a device, serial drivers, discovery from a generator.
