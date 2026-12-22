# Where Power Flows

An interactive animation showing how electrical energy actually travels in a household circuit. It doesn't flow inside the copper. It flows through the electric and magnetic fields in the space around the wires, as the Poynting flow **S = E × B / μ₀**.

**Live app:** https://stuartcooley.github.io/where-power-flows/

## What's in the app

- **Two-wire circuit** (source → hot / neutral → load) in a side view or a 3D axonometric view, showing:
  - the electric field (blue) between the conductors,
  - the magnetic field (magenta) circling each conductor,
  - energy flow (amber) streaming through the space around the wires into the load,
  - electron drift inside the copper, greatly sped up.
- **Modes:** DC, AC at 60 Hz (shown 120× slower), and Pulse (a field front travelling at about 0.66c, slowed about ten million times).
- **Controls, kept within household limits:** voltage 0–240 V; load resistance 1 Ω–1 kΩ; current, linked to both by Ohm's law; wire gauge 14/12/10 AWG with a breaker check; run length; and load power factor from 0.45 leading (capacitive) to 0.30 lagging (inductive), the range measured on household equipment, with one-click presets for ten real appliances.
- **Live readouts:** current, delivered power, power factor, reactive power, wire loss, electron drift speed, signal speed, field strengths, and how far S tilts into the wire.
- **Cross-section view** of the field lines, and an oscilloscope trace of voltage, current and power.
- **Ray-traced clips rendered in Blender:** resistive (heater, PF 1.00), inductive (washing machine, PF 0.57 lagging) and capacitive (laptop charger, PF 0.47 leading). In the reactive cases, energy briefly flows back to the source twice per cycle.

The app is a single self-contained `index.html` written in plain HTML, CSS and JavaScript. It has no build step and no libraries, and it runs offline. Only the fonts load from Google Fonts, falling back to system fonts without a connection.

## Repository layout

```
index.html                  the app
media/                      Blender-rendered clips and poster frames
blender/power_flow_blender.py   script that builds and animates the 3D scene
```

## Rendering your own clips with Blender

The script works in Blender 4.2 or later (tested on 5.3), which is free from blender.org.

**In Blender:** open the Scripting tab, open `blender/power_flow_blender.py`, and choose Run Script. Press Space to play, or Render → Render Animation.

**From a terminal:**

```bash
blender -b -P blender/power_flow_blender.py -- --pf 0.57 --lag --example "washing machine" --render --out /tmp/pf/frame_
ffmpeg -framerate 24 -i /tmp/pf/frame_%04d.png -pix_fmt yuv420p power_flow.mp4
```

Options: `--mode AC|DC|PULSE`, `--volts`, `--amps`, `--phi` (degrees, + lagging / − leading) or `--pf 0.57 --lag` / `--pf 0.47 --lead`, `--example "washing machine"` (name shown in the title), `--seconds`, `--res 1280x720`, `--samples`, `--render`, `--out`, `--blend file.blend`.

The included clips are 1280×720 at 24 fps (96 frames, two slowed AC cycles), rendered with Cycles at 12 samples plus denoising. They took about 15–17 seconds per frame on a 2-core CPU.

## Model assumptions

- Copper resistivity is 1.72 × 10⁻⁸ Ω·m, with 8.49 × 10²⁸ free electrons per m³.
- Conductor centres are about d + 1.6 mm apart, as in NM cable, and the cable's velocity factor is about 0.66.
- For AC the line is treated as quasi-static: the 60 Hz wavelength is about 5,000 km, much longer than any house wiring run.
- Visuals are not to scale. Time is slowed, electron motion and the inward tilt of S are exaggerated, and field brightness is normalized.
