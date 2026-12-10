import { projectAlbersUsa } from '../../data/usAlbersStates'

const DEG2RAD = Math.PI / 180
const RAD2DEG = 180 / Math.PI

export interface GlobeViewParams {
  rotLon: number // Center longitude in degrees (e.g. -97 for North America)
  rotLat: number // Center latitude in degrees (e.g. 38)
  cx: number // Screen center X in SVG/Canvas coordinate space (0..960)
  cy: number // Screen center Y in SVG/Canvas coordinate space (0..600)
  radius: number // Globe radius in coordinate units
}

export interface ProjectedPoint {
  x: number
  y: number
  visible: boolean
  /** Cosine of angular distance from center (1 at front center, 0 at limb, <0 back hemisphere) */
  cosC: number
}

/**
 * Spherical orthographic projection onto a 2D viewport (960x600 coordinate space).
 */
export function projectOrthographic(
  latDeg: number,
  lonDeg: number,
  globe: GlobeViewParams,
  altitudeFactor = 1.0,
): ProjectedPoint {
  const phi = latDeg * DEG2RAD
  const lam = lonDeg * DEG2RAD
  const phi0 = globe.rotLat * DEG2RAD
  const lam0 = globe.rotLon * DEG2RAD

  const sinPhi = Math.sin(phi)
  const cosPhi = Math.cos(phi)
  const sinPhi0 = Math.sin(phi0)
  const cosPhi0 = Math.cos(phi0)
  const dLam = lam - lam0
  const cosDLam = Math.cos(dLam)
  const sinDLam = Math.sin(dLam)

  const cosC = sinPhi0 * sinPhi + cosPhi0 * cosPhi * cosDLam
  const r = globe.radius * altitudeFactor
  const x = globe.cx + r * cosPhi * sinDLam
  const y = globe.cy - r * (cosPhi0 * sinPhi - sinPhi0 * cosPhi * cosDLam)

  return {
    x,
    y,
    visible: cosC >= -0.02,
    cosC,
  }
}

/**
 * Smoothly interpolate between Orthographic 3D Globe (morphT = 0) and
 * USGS Albers Equal-Area Conic flat map (morphT = 1) inside the shared 960x600 frame.
 */
export function projectMorphed(
  latDeg: number,
  lonDeg: number,
  morphT: number,
  globe: GlobeViewParams,
  altitudeFactor = 1.0,
): ProjectedPoint {
  const t = Math.max(0, Math.min(1, morphT))
  if (t >= 0.999) {
    const [fx, fy] = projectAlbersUsa(latDeg, lonDeg)
    return { x: fx, y: fy, visible: true, cosC: 1 }
  }
  const g = projectOrthographic(latDeg, lonDeg, globe, altitudeFactor)
  if (t <= 0.001) {
    return g
  }
  const [fx, fy] = projectAlbersUsa(latDeg, lonDeg)
  return {
    x: g.x + (fx - g.x) * t,
    y: g.y + (fy - g.y) * t,
    visible: t > 0.35 ? true : g.visible,
    cosC: g.cosC + (1 - g.cosC) * t,
  }
}

/**
 * Convert a [lon, lat] polygon ring into an SVG path string at the given morph factor.
 * Handles orthographic limb clamping cleanly when morphT < 0.35.
 */
export function ringsToMorphedSvgPath(
  rings: ReadonlyArray<ReadonlyArray<readonly [number, number]>>,
  morphT: number,
  globe: GlobeViewParams,
): string {
  const paths: string[] = []
  for (const ring of rings) {
    if (ring.length < 3) continue
    let anyVisible = false
    const pts: ProjectedPoint[] = []
    for (const [lon, lat] of ring) {
      const p = projectMorphed(lat, lon, morphT, globe)
      if (p.visible) anyVisible = true
      pts.push(p)
    }
    if (!anyVisible) continue

    const cmds: string[] = []
    for (let i = 0; i < pts.length; i += 1) {
      const p = pts[i]
      // Clamp slightly-over-the-limb vertices to horizon when on the sphere
      let px = p.x
      let py = p.y
      if (morphT < 0.35 && p.cosC < 0) {
        const dx = px - globe.cx
        const dy = py - globe.cy
        const len = Math.hypot(dx, dy) || 1
        px = globe.cx + (dx / len) * globe.radius
        py = globe.cy + (dy / len) * globe.radius
      }
      cmds.push(`${i === 0 ? 'M' : 'L'}${px.toFixed(1)},${py.toFixed(1)}`)
    }
    paths.push(`${cmds.join(' ')} Z`)
  }
  return paths.join(' ')
}

/**
 * Compute great-circle geodesic intermediate points between two [lon, lat] coordinates,
 * elevated along a graceful parabolic arc in Globe mode and flattened cleanly in Albers mode.
 */
export function buildMorphedArcPath(
  fromLonLat: readonly [number, number],
  toLonLat: readonly [number, number],
  morphT: number,
  globe: GlobeViewParams,
  steps = 24,
): { d: string; midX: number; midY: number; visible: boolean } {
  const [lon1, lat1] = fromLonLat
  const [lon2, lat2] = toLonLat

  const toVec = (lon: number, lat: number): [number, number, number] => {
    const phi = lat * DEG2RAD
    const lam = lon * DEG2RAD
    return [
      Math.cos(phi) * Math.cos(lam),
      Math.cos(phi) * Math.sin(lam),
      Math.sin(phi),
    ]
  }

  const v1 = toVec(lon1, lat1)
  const v2 = toVec(lon2, lat2)
  const dot = Math.max(-1, Math.min(1, v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2]))
  const omega = Math.acos(dot)

  const cmds: string[] = []
  let visibleCount = 0
  let midX = globe.cx
  let midY = globe.cy

  const flatLift = Math.min(48, Math.max(18, omega * 120))

  for (let i = 0; i <= steps; i += 1) {
    const u = i / steps
    let vx: number
    let vy: number
    let vz: number
    if (omega < 1e-4) {
      vx = v1[0]
      vy = v1[1]
      vz = v1[2]
    } else {
      const sinO = Math.sin(omega)
      const w1 = Math.sin((1 - u) * omega) / sinO
      const w2 = Math.sin(u * omega) / sinO
      vx = v1[0] * w1 + v2[0] * w2
      vy = v1[1] * w1 + v2[1] * w2
      vz = v1[2] * w1 + v2[2] * w2
    }
    const lat = Math.asin(Math.max(-1, Math.min(1, vz))) * RAD2DEG
    const lon = Math.atan2(vy, vx) * RAD2DEG

    // Graceful luminous arc elevation above the sphere (inspired by @uixninja)
    const parabola = 4 * u * (1 - u)
    const alt = 1 + parabola * Math.min(0.14, 0.04 + omega * 0.14) * (1 - morphT)
    const pt = projectMorphed(lat, lon, morphT, globe, alt)
    const liftedY = pt.y - parabola * flatLift * morphT

    if (pt.visible) {
      visibleCount += 1
      cmds.push(`${cmds.length === 0 ? 'M' : 'L'}${pt.x.toFixed(1)},${liftedY.toFixed(1)}`)
    }
    if (i === Math.floor(steps / 2)) {
      midX = pt.x
      midY = liftedY
    }
  }

  return {
    d: cmds.join(' '),
    midX,
    midY,
    visible: visibleCount >= 3,
  }
}

export function normalizeLon(lon: number): number {
  let out = ((lon + 180) % 360 + 360) % 360 - 180
  if (out === -180) out = 180
  return out
}
