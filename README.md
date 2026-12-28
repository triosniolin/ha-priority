# Priority Command Arbitration for Home Assistant

Give every command a level of authority, so a manual action and an automation can disagree without
one silently clobbering the other.

## The problem

An automation turns the porch light on at dusk. You turn it off, because you are going to bed early.
Twenty minutes later another automation turns it back on. Or the "restore" automation you wrote to
clean up afterwards puts back a state that stopped being true an hour ago.

The usual fixes are an `input_boolean` guard, a scene you capture and restore, or a set of
automations that all know about each other. They work until two of them disagree. If anything
changes while your override is active, the state you captured is already stale by the time you
restore it.

Home Assistant already records **context**: every service call carries who or what triggered it, so
you can trace it afterwards or branch on it in a template. What it has no notion of is
**authority**. Nothing arbitrates between two callers that both want the same entity. Every service
call is a naked write, and the last one wins.

Building automation solved this a long time ago. BACnet gives every commandable point a priority
array: sixteen levels, the lowest-numbered occupied level wins, and writers release their claim when
they are done. This is that idea, trimmed to eight levels because sixteen is more than a house needs.

## What it looks like

Open any supported entity. Without any overrides, there is a level picker, a lease picker, and one
row showing that ordinary traffic holds the entity:

<img src="docs/images/more-info-default.png" alt="More-info dialog with no overrides" width="480">

With two overrides in place, you can see the whole array and what is queued behind what is winning:

<img src="docs/images/more-info-overrides.png" alt="More-info dialog showing three occupied levels" width="480">

Manual Emergency is driving, so the light is off. Each level carries its own remaining lease and can
be released on its own, or all at once.

The pickers are **modifiers, not buttons**. Choose a level and an optional expiry, then use the
entity's ordinary controls (the toggle, the brightness slider, the cover position handle) and those
commands carry the level you picked. Set a light to 47% at Manual Emergency for half an hour and
that is exactly what gets written. The level picker starts on whatever level your own commands use,
which is Default unless you changed it in the options; choose Default there to write level 8 anyway.

<img src="docs/images/priority-picker.png" alt="The level picker open, showing every level" width="560">

## The levels

| Level | Name | Who writes here |
|---|---|---|
| 1 | Manual Emergency | You, overriding everything |
| 2 | Automatic Emergency | Life-safety automations (smoke, freeze, water leak) |
| 3 | Manual | You, when you do not want ordinary automations interfering |
| 4 | Automatic | An automation that needs to hold against ordinary traffic |
| 5 | Occupancy | Motion and presence lighting, occupied-room setpoints |
| 6 | Peak Demand Limit | Loads shed or held for a utility peak window |
| 7 | Scheduled | Time-of-day baselines and background writers like adaptive lighting |
| 8 | **Default** | **Everything else** |

The lowest-numbered occupied level drives the device. Writes at the same level replace each other.
A command at 3 cannot be overridden by an automation writing at 4, but a smoke alarm writing at 2
still gets through.

When a level is released, control falls to the next occupied level down, and that command is
re-issued **as it stands right now**, not as a snapshot taken when the override began.

### Renaming levels

Every name is yours to change, from the **Level names** section of the integration's **Configure**
dialog. The numbers are what arbitrate, so renaming 2 to "Burst pipe" changes every picker, logbook
entry and service form, but never what outranks what. Leave a field blank to get the shipped name
back.

## It changes nothing until you ask it to

Everything defaults to level 8, including automations. Since same-level writes replace each other, a
house that never mentions priority behaves exactly as it does today: last command wins, and you can
always countermand an automation from the app (though that automation may fire again and countermand
you).

If you already have `input_boolean` guards, you do not have to remove them to try this. Leave them
in whatever state disables them and they simply stay out of the way.

That default is deliberate. Splitting it (automations at 4, people at 3) is the faithful BACnet
reading, and it is wrong here. Home Assistant automations fire and forget; there is no relinquish
idiom. Level 4 would fill up and never drain, and every entity an automation had ever touched would
go deaf to the UI. Arbitration has to be something you opt into per command, not something that
accumulates behind your back.

## Two worked examples

### Two automations that wanted the same light

On a time-of-use rate plan, a light turns orange during peak hours as a reminder not to start the
oven. That same light is also useful for illumination, so it comes on as a white light in sync with
another light nearby.

Without arbitration, those two automations have to know about each other so they do not fight, and
the coupling gets worse every time a third reason to touch that light appears.

With it, the sync automation fires at Default and the alert automation fires at Automatic. Automatic
outranks Default, so during peak hours the alert wins no matter what the light was doing. At the end
of peak, the alert automation releases its level:

```yaml
# peak starts
- action: light.turn_on
  target: {entity_id: light.kitchen}
  data:
    rgb_color: [255, 140, 0]
    priority: 4          # Automatic

# peak ends
- action: priority.relinquish
  target: {entity_id: light.kitchen}
  data: {priority: 4}
```

On release, control falls to whatever the sync automation currently wants, which is re-issued as it
stands at that moment. Neither automation contains a single line about the other, and each still
does exactly one job.

### An interlock that ordinary automations cannot undo

A well pump should cut out when the energy monitor says it is sucking air, and it should stay out
until a person clears it, even though another automation also commands that relay on its own
schedule.

Writing the cut at Automatic Emergency does that:

```yaml
- action: switch.turn_off
  target: {entity_id: switch.pump}
  data:
    priority: 2          # Automatic Emergency
```

The scheduling automation keeps running and keeps writing at Default. Those writes are recorded, not
dispatched, because level 2 outranks them. The pump stays off until someone calls
`priority.relinquish` on level 2, at which point the schedule takes over again with whatever it
currently wants.

Note that no `priority_ttl` is set here. That is the right call for a safety interlock, and it is
also the case worth being careful about: an indefinite hold stays until something releases it. See
the caveats.

## Temporary overrides

"Turn this light on for twenty minutes, then put it back" has never had a clean answer. The usual
shape is turn on, `delay`, turn off. That breaks if anything else touches the light meanwhile, it
breaks across a restart, and it hardcodes "off" as the thing to return to even when that was never
true.

Give the command a level and a lease instead. Say an automation turns `light.porch` off at 10pm, at
Default, and at 9pm you want it kept on for two hours:

```yaml
action: light.turn_on
target:
  entity_id: light.porch
data:
  brightness_pct: 60
  priority: 3              # Manual
  priority_ttl: "02:00:00"
```

The array now holds:

```
3  Manual    turn_on    2h 0m left    <- driving
8  Default   turn_on
```

At 10pm the automation fires. The light does not turn off. Home Assistant records that something
wants it off at level 8, but level 8 did not win:

```
3  Manual    turn_on    1h 0m left    <- driving
8  Default   turn_off
```

At 11pm the lease expires and level 3 clears. Default is the only occupied level left, so its
command is dispatched and the light goes off:

```
8  Default   turn_off                 <- driving
```

Notice what did not happen: nothing was captured at 9pm and replayed at 11pm. The lease does not
turn the light off, it stops overriding, and Default's command is dispatched as it stands at that
moment. That is why an expiring override lands on Default rather than on the prior state. Had the
automation wanted the light on at 11pm, it would have stayed on, because its command was outranked
the whole time rather than discarded. A lease also survives a restart, which a `delay` does not.

Omit `priority_ttl` (or pass `0`) to hold until something releases it. An override with no end is
easy to issue and easy to forget, and until it is released everything underneath it is dead. It is
rejected at level 8, which has nothing below it to expire back to.

## Physical switches

Now suppose that at 10:30pm, with half an hour still left on that override, you walk over and hit
the switch on the light itself.

Home Assistant sees the state change and knows it did not command it, so it attributes the change to
a person and records it at Default. It does **not** re-send the on command. Your override stays in
the array until it expires or something outranks it, but nothing is re-asserted against you while
Home Assistant is running. The house should not argue with someone standing at a light switch.

Wall switches, vendor apps and Zigbee group commands are all handled this way.

## Holding over a thermostat

A hold over a controller that decides what to send by reading the device needs one extra step before
you release it. `generic_thermostat` is the common one, but `generic_hygrostat` and plenty of
blueprints work the same way.

Say a lockout holds `switch.heater` off at level 4 while the thermostat above it is set to heat. The
thermostat sends `turn_on`, which lands at Default under the hold and does nothing, which is the
point. Later the thermostat is turned off. It only sends `turn_off` if the switch reads on, and the
switch reads off because of the hold, so it sends nothing. Default still holds `turn_on`, and when
the lockout releases, the array replays it; the heater comes on with nothing left that wants it on.

That's the array doing its job, same as a BACnet relinquish. Dropping the stale command instead would
break the normal case, where a thermostat that is still calling for heat should get its `turn_on`
back when the hold ends. The real problem is that the thermostat reads its own output back from the
device rather than from what it sent.

Checking after the release doesn't work either. `priority.relinquish` returns once the command is
sent, not once the device confirms it, so a guard that looks for the switch coming on is racing the
radio; on Z-Wave it ran about 200 ms after the release and still read off.

So fix Default before releasing. If the thermostat is off, write `turn_off` at Default first; the
hold still wins, so nothing is sent to the device, and the release then replays the `turn_off`
instead:

```yaml
- if:
    - condition: state
      entity_id: climate.heater
      state: "off"
  then:
    - action: switch.turn_off
      target:
        entity_id: switch.heater
- action: priority.relinquish
  target:
    entity_id: switch.heater
  data:
    priority: 4
```

To see what a release will fall back to, the `Active overrides` sensor publishes the Default command
under each held entity as `default` in its `overrides` attribute, and it's null when Default is
empty.

## Merging with the levels below

By default the winning level takes the whole device. An override that only turns a light on still
blocks every brightness and color change underneath it, so adaptive or circadian lighting stops
adjusting until the override is released. That is deliberate (an override exists so automations
stop fighting you), but it is not always what you meant.

Turn on **Enable merging with lower levels** in the options. Then pass `priority_merge: true` on a call,
or turn on **Merge by default** to make it the norm, and the winning command keeps what it names for
itself while anything it leaves unset is filled in from the same service at the levels below:

```yaml
action: light.turn_on
target:
  entity_id: light.living_room
data:
  priority: 3
  priority_merge: true
```

With adaptive lighting writing color and brightness at level 7, the light stays on at Manual and
keeps adapting. Name a brightness in the override and it keeps that brightness while the color still
follows the levels below. A thermostat held at 72 with `climate.set_temperature` keeps whatever
`hvac_mode` the schedule below it sets.

A merge only fills gaps in one service call, so it does something where a service carries more than
one setting:

| Service | Merged groups |
|---|---|
| `light.turn_on` | brightness (`brightness`, `brightness_pct`), color (every color field, plus `white`, which also counts as brightness), `transition` |
| `fan.turn_on` | speed (`percentage` or `preset_mode`) |
| `climate.set_temperature` | setpoint (`temperature`, or `target_temp_low` and `target_temp_high`), `hvac_mode` |
| `water_heater.set_temperature` | `temperature`, `operation_mode` |

Every other arbitrated service accepts the field, but its payload has nothing left to fill, so the
winner is sent as it stands.

The rules, walking down from the winner:

- Only levels holding the same service contribute, and the highest one that names a group wins that
  group.
- A level that would turn the device off contributes nothing: a `turn_off`, a light at brightness 0,
  a fan at 0%, `hvac_mode: "off"` or `operation_mode: "off"`. A lower level can never switch off a
  device the winner holds on.
- Anything not in the table above (a light's `effect`, `flash`, `profile` or relative
  `brightness_step`, for example) stops the walk; nothing at or below that level is merged. A winner
  carrying one does not merge at all.
- A level without the flag inherits it from the level above. An explicit `priority_merge: false` lower
  down is merged in and then stops the walk.
- If the merged command would fail the domain's own validation, the winner is sent alone.

On a dashboard, the more-info picker, the tile card feature and the control card show a **Merge**
toggle beside the level for any entity with a service in the table. It starts at the Merge by default
setting and travels with the level you pick, so the next ordinary command carries it.

When a lower level changes something the winner is taking from it, the merged command is sent again,
so the device follows along. `priority_merge: false` on a call holds the whole device the old way even
with Merge by default on.

With merging disabled nothing merges, the cards drop the toggle and the action editors drop the
field. A `priority_merge` already written into an automation is ignored rather than rejected, so turning
the feature off never breaks one.

## Using it in YAML

Every arbitrated service takes three extra fields alongside whatever it already accepts:

```yaml
action: cover.set_cover_position
target:
  entity_id: cover.garage
data:
  position: 40
  priority: 3
  priority_ttl: "03:00:00"
```

`priority_merge`, described above, is the third. All three appear as real form fields in the automation
editor, the script editor, Developer Tools and button tap actions, so you get a proper dropdown
rather than having to remember the YAML. The integration rewrites the affected service descriptions
at runtime.

## Services

Four services are registered for scripts that need to write, release or inspect an array directly.

### `priority.set`

Writes a level without going through the domain service.

```yaml
action: priority.set
target:
  entity_id: light.porch
data:
  priority: 3
  service: turn_on
  data:
    brightness: 200
  priority_ttl: "00:30:00"     # optional
```

| Field | Required | Notes |
|---|---|---|
| `priority` | yes | 1 to 8 |
| `service` | yes | The bare domain service (`turn_on`, `set_temperature`). The domain comes from the target entity. |
| `data` | no | The payload that service would take |
| `priority_ttl` | no | Duration. Rejected at level 8. |
| `priority_merge` | no | Overrides Merge by default for this slot. Ignored while merging is disabled. |

Both the service and the payload are validated before anything is written, and every target is
validated before any slot is written. A slot that cannot dispatch would still win arbitration and
sit there holding the entity with nothing driving it, which is a silent black hole.

### `priority.relinquish`

Clears one level. If that level was in control, whatever occupies the next level down is re-driven
using its current command.

```yaml
action: priority.relinquish
target:
  entity_id: light.porch
data:
  priority: 1
```

You do not need to re-issue the level below. Releasing 1 when Manual (3) is occupied lands control
on 3 by itself.

### `priority.relinquish_all`

Clears every level above Default.

```yaml
action: priority.relinquish_all
target:
  entity_id: light.porch
```

### `priority.get`

Returns the full array. This is a response service.

```yaml
action: priority.get
target:
  entity_id: light.porch
response_variable: priority_state
```

The response has the arrays under `arrays`, keyed by entity id, and `default_priority`, the level a
command from whoever made this call gets when it names none:

```yaml
default_priority: 8
arrays:
  light.porch:
    entity_id: light.porch
    effective_priority: 1
    effective_priority_name: Manual Emergency
    effective_command:
      domain: light
      service: turn_on
      data: {brightness: 200}
      written_at: "2026-08-14T04:11:07.882Z"
      written_by: <user id or automation entity id>
      expires_at: "2026-08-14T04:41:07.882Z"   # null if no lease
    slots:
      "1": {domain, service, data, written_at, written_by, expires_at}
      "2": null
      "3": null
      "4": null
      # ...
      "8": {...}
```

Notes that will save you an hour:

- **Slot keys are strings**, `"1"` through `"8"`, not integers.
- The `effective_*` fields are `null` only when *nothing at all* holds the entity, which is not the
  same as Default holding it. An ordinary command lands at 8 and reports as level 8. In practice
  `null` shows up after a restart, for an entity nothing has commanded yet.

So the test for "something is overriding this" is:

```yaml
- condition: template
  value_template: >
    {{ priority_state.arrays['light.porch'].effective_priority not in [8, none] }}
```

and to branch on a specific level:

```yaml
- condition: template
  value_template: >
    {{ priority_state.arrays['light.porch'].effective_priority == 1 }}
```

### A double-click that drops an override

Releasing an emergency hold early and putting something specific underneath it is two calls in a
script, no UI required:

```yaml
- action: priority.relinquish
  target: {entity_id: light.kitchen}
  data: {priority: 1}

- action: priority.set
  target: {entity_id: light.kitchen}
  data:
    priority: 3
    service: turn_on
    data: {brightness: 200}
```

## Dashboard cards

**`custom:priority-feature`** is a tile card feature, not a card. Add it to any tile card and the
same pickers and array appear there:

```yaml
type: tile
entity: switch.garage_loft
features:
  - type: custom:priority-feature
```

<img src="docs/images/tile-feature.png" alt="Two tile cards with the priority feature, one held and one not" width="480">

This uses a supported frontend extension point, unlike the more-info row, so it is the safest of the
three UI surfaces. The tile on the right has nothing recorded, which is what an untouched entity
looks like.

**`custom:priority-overrides-card`** lists everything currently held, with one-click release:

<img src="docs/images/overrides-card.png" alt="Priority overrides card" width="440">

**`custom:priority-control-card`** issues commands at a level, for a chosen set of entities:

<img src="docs/images/control-card.png" alt="Priority control card" width="440">

Taking, releasing and expiring an override are all written to the entity's logbook, so the history
shows what held it and when. There is also an `Active overrides` sensor whose state is the number of
levels currently held, with the details in its attributes, including the Default command each held
entity will fall back to on release.

## Supported domains

`light`, `switch`, `fan`, `cover`, `climate`, `water_heater`, `humidifier`, `siren`, `lock`,
`valve`, `media_player`, `input_boolean`, `input_number`.

Only services that actually command a device are wrapped (`light.turn_on`, `cover.set_cover_position`,
`climate.set_temperature` and so on). Queries and configuration services, and every other domain,
pass through untouched.

## Configuration

Set at install time and changeable afterwards from the integration's **Configure** button.

| Option | Default | What it does |
|---|---|---|
| Scope | All entities | Arbitrate every entity in the supported domains, or only a selected set |
| Excluded entities | none | Never arbitrated, even under `all` |
| Managed entities / areas / labels | none | Under `selected` scope, what to include |
| Default priority for users | 8 | The level a command gets when a person does not name one |
| Default priority for particular users | none | A level for one user in place of the default for users; see below |
| Default priority for automations | 8 | The same, for automations |
| Track out-of-band changes | on | Record physical switches and vendor apps at Default |
| Enable merging with lower levels | off | Lets an override fill in what it leaves unset from the levels below; see above |
| Merge by default | off | Whether an override merges when it does not say `priority_merge` itself |
| Level names | shipped names | Rename any level; see above |

Changing the default-priority options away from 8 is the one setting that can surprise you, for
the reasons in the section above about why everything defaults to 8.

### Giving one user their own default

Anything that signs in to Home Assistant counts as a user, not only people. Node-RED, AppDaemon and
REST scripts act as whichever user their token belongs to, and voice commands through Home Assistant
Cloud (Alexa and Google) act as a user called Home Assistant Cloud. Add a row for that user to give
their commands a level of their own: Node-RED at whatever your automations use, for example, or voice
at 3 so it holds against automations.

If you set up Google Assistant or Alexa yourself, without Home Assistant Cloud, commands arrive as the
account you signed in with when you linked it. If that is your own account, a row for it catches your
taps in the app too; link the assistant with a separate Home Assistant user to keep them apart.

A `priority` in the command still wins over the row. A row at any level but 8 holds until something
releases it, so a light turned off by voice at 3 stays off for ordinary automations until then.

A voice assistant has no release button, so a row can also be set to **release when they undo it**.
A command that asks for what the levels below already want then clears that user's hold instead of
setting another. Say "turn on the kitchen" and it holds on; say "turn off the kitchen" later, and if
off is what is underneath anyway, the hold is gone and automations are back in charge. If something
underneath wants the light on, "off" is a real override and holds. The same rule means "turn off
everything" does not leave a hold on lights that were already meant to be off. The other side of it
is that "off" will not keep a light off when nothing was asking for it to be on, so a motion
automation can still turn it on. A command that names a `priority` or a `priority_ttl` always holds.

Only a hold that user set is released, never one somebody else put at the same level. An automation
that mirrors their command onto the same light, such as one that keeps a light in step with a switch,
does not count as something underneath wanting it.

To release by name instead, put `priority.relinquish` in a script and expose the script to the
assistant. Google and Alexa both see it as a scene:

```yaml
script:
  release_kitchen_lights:
    alias: Release kitchen lights
    sequence:
      - action: priority.relinquish
        target:
          entity_id: light.kitchen
        data:
          priority: 3
```

Automations, and any scripts they run, have no user and keep the default for automations.

## Installation

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=triosniolin&repository=ha-priority&category=integration)
[![Add the integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=priority)

HACS, Custom repositories, add `https://github.com/triosniolin/ha-priority` as an Integration,
install, restart, then add **Priority Command Arbitration** from Settings, Devices & Services. Or
copy `custom_components/priority` into your config directory and restart.

Before 0.1.7 the integration did not appear in the Add Integration list at all; on an older version
the second button above starts the setup directly.

### Upgrading from 0.1.x

0.2.0 moves Default from 5 to 8 to make room for three new levels; 1 to 4 are unchanged. The upgrade
moves your saved default-priority options for you. Anything you wrote by hand still needs a look:

- A `priority: 5` in an automation or script now means Occupancy, a level that holds and survives a
  restart; delete it to get Default back.
- A `priority-control-card` with `default_priority: 5` should become `8`.
- Templates comparing `effective_priority` against `5` should compare against `8`.

**Hard-refresh your browser afterwards** so the dashboard parts load. The cards register themselves,
so there is no Lovelace resource step.

Home Assistant 2026.8.1 or newer. Not in the HACS default store yet.

## How it works

No fork of Home Assistant is required. For each arbitrated service the integration takes the
`Service` object already in the registry and registers a wrapper under the same name. The wrapper
holds the arbitration decision; the captured original is the only thing that ever touches a device.

Dispatch deliberately does not go back through `hass.services.async_call`. The captured job is
invoked directly, which makes recursion structurally impossible rather than something a guard flag
has to catch, and means one relinquish produces exactly one dispatch.

Changes that do not match any dispatch of ours are attributed to the physical world and recorded at
Default.

Another integration can wrap the same service; Adaptive Lighting does this to `light.turn_on`. The
wrapper always ends up outermost, whichever loads first: a handler registered over ours is wrapped in
turn, and the layer it buried passes straight through. Arbitration happens once, on the call as the
caller made it, and the other integration still sees every command that is actually sent.

## Caveats

Read the first two. They are the ones that could actually cost you something.

### It rewrites the service registry

For every supported service (about fifty of them) this pulls the registered handler out of the live
service registry and registers a wrapper over the same name. That is the central bet, and it rests
on Home Assistant internals rather than public API: `async_services_internal()`, the shape of
`Service`, and the target-resolution helpers.

Those can change in any core release. The code is careful about it (a marker so a reload cannot
double-wrap, a suspend flag so re-registering does not retrigger the registration listener, originals
restored on unload) but careful does not help if core renames something. The realistic bad day is an
upgrade after which supported entities stop responding, fixed by removing the config entry.

Two things reduce that risk rather than just describing it. `tests/test_core_contract.py` asserts
every core internal this depends on, so a break is one obvious failure naming exactly what moved
instead of eighty confusing ones. CI runs that suite weekly against current Home Assistant, so a core
release that breaks it shows up as a red build rather than as your lights going unresponsive.

### A suppressed command reports success

If a level is holding an entity and something lower tries to move it, the command is recorded and not
dispatched. The service call still returns successfully. There is no error to the caller, so a
script, a voice assistant or a dashboard button will all look like they worked.

For a light that is mildly confusing. For `lock` and `valve` it is worth thinking about first: a
forgotten indefinite override on a lock is a genuinely bad failure mode. Either use `priority_ttl` so
overrides expire on their own, or exclude those entities in the options flow. The `Active overrides`
sensor and the overrides card exist to make a forgotten hold visible, but they only help if you look.

### Everything else

- **It is new.** It is in daily production use and has a test suite behind it, but the user base is
  small. Treat it accordingly.
- The more-info row patches a compiled frontend element, because there is no supported way for a
  custom integration to add controls to a built-in card. It is written to fail closed: if a Home
  Assistant update breaks it, the row stops appearing and nothing else changes. The tile card feature
  uses a supported extension point and is the fallback.
- Every override level (1 to 7) is restored across a restart, leases included. A lease that lapsed
  while Home Assistant was down is dropped rather than resurrected. Level 8 is not restored, since it
  is ordinary last-wins traffic and a stored copy of it would be a claim about physical reality that
  may have moved while Home Assistant was down.
- A restored hold at level 1 or 2 is re-issued once, about half a minute after startup finishes.
  Nothing else is. While Home Assistant is running the array is never re-asserted against reality,
  but a restart is the one case that rule does not cover honestly: a change during downtime was
  observed by nobody, so a power blip that dropped a relay looks identical to a person deciding
  something. At the emergency levels that is worth one command; at 3 and 4 it is not, and silently
  re-commanding devices on every boot would be too surprising to do on your behalf. Entities still
  unavailable at that point are skipped and picked up when they return.
- Home Assistant group helpers (light, switch, fan, cover, valve, media_player) reach their members
  through the group's own forwarding, and each member records that call at the group's level and
  lease. The group only forwards when a command actually takes control of it, so a write that loses
  on the group is stored on the group and never reaches the members. A member's array shows what the
  group sent it, not everything written to the group; the two line up again whenever the group falls
  back to a level, because that is sent too. `relinquish` and `relinquish_all` on a group release the
  members as well. ZHA and Zigbee2MQTT native groups go out as one radio command that Home Assistant
  never sees per member, so their members record the change at Default.
- A switch shown as another type (Home Assistant's "Show as" setting) works like a group of one: a
  command on the fan, light, cover, siren, lock or valve reaches the switch at the same level, and
  releasing it releases the switch. Template entities pass the level on too, but nothing records
  which entities a template controls, so releasing the template entity leaves them held; release
  those entities themselves, or give the command a `priority_ttl`.
- A siren held on is not set off again when it reconnects or after a restart, since it may have
  finished sounding. The hold itself stays until it is released.
- `entity_id: all` is arbitrated. A goodnight scene or an "all off" sweep will not defeat your
  overrides: held entities are skipped, everything else is switched normally. This was not true
  before 2026-08-11, when `all` bypassed arbitration entirely.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-test.txt
.venv/bin/python -m pytest tests/     # integration behaviour
node tests/card_test.js               # frontend logic
```

## Licence

Apache 2.0, matching Home Assistant core so the code can be proposed upstream without a relicensing
step.
