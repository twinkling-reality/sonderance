import { projectAlbersUsa } from '../../data/usAlbersStates'

const DEG2RAD = Math.PI / 180
const RAD2DEG = 180 / Math.PI

export interface GlobeViewParams {
  rotLon: number // Center longitude in degrees (e.g. -97 for North America)
  rotLat: number // Center latitude in degrees (e.g. 38)
  cx: number // Screen center X in SVG/Canvas coordinate space
  cy: number // Screen center Y in SVG/Canvas coordinate space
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
 * Spherical orthographic projection onto a 2D viewport.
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
    visible: cosC >= -0.015,
    cosC,
  }
}

/**
 * Smoothly interpolate between Orthographic 3D Globe (morphT = 0) and
 * USGS Albers Equal-Area Conic flat map (morphT = 1).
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

function projectToRim(p: ProjectedPoint, globe: GlobeViewParams): [number, number, number] {
  const dx = p.x - globe.cx
  const dy = p.y - globe.cy
  const ang = Math.atan2(dy, dx)
  return [
    globe.cx + Math.cos(ang) * globe.radius,
    globe.cy + Math.sin(ang) * globe.radius,
    ang,
  ]
}

/**
 * Convert a [lon, lat] polygon ring set into a clean SVG path string at the given morph factor.
 * On the 3D sphere (morphT < 0.35), smoothly interpolates horizon crossings and walks
 * along the spherical limb arc so large continents never tear or draw chords across the globe.
 */
export function ringsToMorphedSvgPath(
  rings: ReadonlyArray<ReadonlyArray<readonly [number, number]>>,
  morphT: number,
  globe: GlobeViewParams,
): string {
  const paths: string[] = []
  const onSphere = morphT < 0.35

  for (const ring of rings) {
    if (ring.length < 3) continue
    let visibleCount = 0
    const pts: ProjectedPoint[] = new Array(ring.length)
    for (let i = 0; i < ring.length; i += 1) {
      const [lon, lat] = ring[i]
      const p = projectMorphed(lat, lon, morphT, globe)
      if (p.cosC > 0) visibleCount += 1
      pts[i] = p
    }
    if (onSphere && visibleCount === 0) continue

    const outPts: Array<[number, number]> = []

    if (!onSphere) {
      for (const p of pts) {
        outPts.push([p.x, p.y])
      }
    } else {
      for (let i = 0; i < pts.length; i += 1) {
        const curr = pts[i]
        const prev = i > 0 ? pts[i - 1] : pts[pts.length - 1]

        if (curr.cosC >= 0) {
          if (prev.cosC < 0 && outPts.length > 0) {
            // Re-entering front hemisphere: walk cleanly along the circular limb from last rim point
            const tHit = Math.max(0, Math.min(1, -prev.cosC / (curr.cosC - prev.cosC || 1e-6)))
            const hitP: ProjectedPoint = {
              x: prev.x + (curr.x - prev.x) * tHit,
              y: prev.y + (curr.y - prev.y) * tHit,
              visible: true,
              cosC: 0,
            }
            const [rx1, ry1, a1] = projectToRim(hitP, globe)
            const last = outPts[outPts.length - 1]
            const a0 = Math.atan2(last[1] - globe.cy, last[0] - globe.cx)
            let da = a1 - a0
            while (da > Math.PI) da -= Math.PI * 2
            while (da < -Math.PI) da += Math.PI * 2
            const steps = Math.max(1, Math.min(18, Math.ceil(Math.abs(da) / 0.14)))
            for (let s = 1; s < steps; s += 1) {
              const a = a0 + (da * s) / steps
              outPts.push([
                globe.cx + Math.cos(a) * globe.radius,
                globe.cy + Math.sin(a) * globe.radius,
              ])
            }
            outPts.push([rx1, ry1])
          }
          outPts.push([curr.x, curr.y])
        } else {
          // Back hemisphere: if transitioning from front, snap exit onto limb; otherwise track rim smoothly
          if (prev.cosC >= 0) {
            const tHit = Math.max(0, Math.min(1, prev.cosC / (prev.cosC - curr.cosC || 1e-6)))
            const hitP: ProjectedPoint = {
              x: prev.x + (curr.x - prev.x) * tHit,
              y: prev.y + (curr.y - prev.y) * tHit,
              visible: true,
              cosC: 0,
            }
            const [rx, ry] = projectToRim(hitP, globe)
            outPts.push([rx, ry])
          } else if (outPts.length === 0) {
            const [rx, ry] = projectToRim(curr, globe)
            outPts.push([rx, ry])
          }
        }
      }
    }

    if (outPts.length < 3) continue
    const cmds = outPts.map(
      ([x, y], idx) => `${idx === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`,
    )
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
  steps = 28,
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

  const flatLift = Math.min(44, Math.max(16, omega * 110))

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

    const parabola = 4 * u * (1 - u)
    const alt = 1 + parabola * Math.min(0.12, 0.035 + omega * 0.13) * (1 - morphT)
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
  let out = (((lon + 180) % 360) + 360) % 360 - 180
  if (out === -180) out = 180
  return out
}
