import { useEffect, useRef } from 'react'
import {
  GUIDE_PALETTES,
  type GuideFeeling,
  type GuideFormMode,
} from './guideStates'

export type SentinelMode = GuideFormMode
export type SonderanceTheme = 'light' | 'dark'

export interface ArchivalGuideCanvasProps {
  mode: GuideFormMode
  theme: SonderanceTheme
  feeling?: GuideFeeling
  width?: number
  height?: number
  interactivePointer?: boolean
  className?: string
  testId?: string
}

const VERTEX_SHADER_SRC = `
attribute vec2 a_position;
varying vec2 v_uv;
void main() {
  v_uv = a_position * 0.5 + 0.5;
  gl_Position = vec4(a_position, 0.0, 1.0);
}
`

// Pure WebGL1 (GLSL ES 1.00) luminous painterly mineral companion shader inspired by
// @joshkim456's cursor-tracking bust + smooth melt-into-thinking-orb with fine stipple
// dissolving edges and expressive self-illuminated white eyes — 100% offline zero-CDN.
const FRAGMENT_SHADER_SRC = `
precision mediump float;

varying vec2 v_uv;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_orbMix;      // 0.0 = humanoid archival bust, 1.0 = hovering luminous orb
uniform vec2 u_pointer;      // normalized pointer look offset (-1..1)
uniform float u_blink;       // 0.0 = open, 1.0 = blinked closed
uniform float u_eyeOpen;     // vertical eye aperture
uniform float u_eyeTilt;     // subtle emotional tilt
uniform float u_fringeAmp;   // subtle organic stipple fringe amplitude
uniform float u_flowSpeed;   // fluid gradient velocity
uniform vec3 u_bg;
uniform vec3 u_colA;
uniform vec3 u_colB;
uniform vec3 u_colC;

float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float smin(float a, float b, float k) {
  float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
  return mix(b, a, h) - k * h * (1.0 - h);
}

// Smooth organic value noise for watercolor / mineral pigment flow
float vnoise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  float a = hash21(i);
  float b = hash21(i + vec2(1.0, 0.0));
  float c = hash21(i + vec2(0.0, 1.0));
  float d = hash21(i + vec2(1.0, 1.0));
  return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

void main() {
  vec2 p = v_uv * 2.0 - 1.0;
  p.x *= u_resolution.x / max(u_resolution.y, 1.0);

  float t = u_time;
  float breath = sin(t * 1.15) * 0.016;

  // 3D pointer-tracking subtle head sway & parallax
  vec2 look = clamp(u_pointer, vec2(-1.0), vec2(1.0));
  vec2 headShift = vec2(look.x * 0.09, look.y * 0.055 + breath);
  float tiltAngle = -look.x * 0.11;
  float ca = cos(tiltAngle);
  float sa = sin(tiltAngle);
  mat2 headRot = mat2(ca, -sa, sa, ca);

  // 1) Humanoid Bust SDF (oval head + tapered neck + gentle dissolving shoulders)
  vec2 hp = headRot * (p - (vec2(0.0, 0.24) + headShift));
  // Subtle undulating crown ripple (very gentle on solemn, expressive on listening)
  float headAng = atan(hp.y, hp.x);
  float crownWave = sin(headAng * 7.0 + t * 2.1) * cos(headAng * 4.0 - t * 1.4)
                  * u_fringeAmp * smoothstep(-0.1, 0.55, hp.y);
  vec2 headRad = vec2(0.32, 0.39);
  float dHead = (length(hp / headRad) - 1.0) * 0.33 - crownWave;

  vec2 np = p - vec2(look.x * 0.035, -0.14 + breath * 0.4);
  float dNeck = (length(np / vec2(0.135, 0.22)) - 1.0) * 0.15;

  vec2 sp = p - vec2(look.x * 0.015, -0.66);
  float dShoulders = (length(sp / vec2(0.58, 0.42)) - 1.0) * 0.42;

  float bustSdf = smin(dHead, smin(dNeck, dShoulders, 0.11), 0.14);

  // 2) Hovering Luminous Thinking Orb SDF (neck & shoulders melt seamlessly into sphere!)
  vec2 op = p - vec2(look.x * 0.06, 0.04 + sin(t * 1.65) * 0.035);
  float orbAng = atan(op.y, op.x);
  float orbRipple = (sin(orbAng * 9.0 + t * 2.8) * 0.55 + sin(orbAng * 5.0 - t * 2.1) * 0.45)
                  * (u_fringeAmp + 0.016);
  float orbSdf = length(op) - (0.43 + orbRipple);

  // Seamless continuous morph between humanoid archival bust and hovering harmonic orb
  float formSdf = mix(bustSdf, orbSdf, u_orbMix);

  // Bottom shoulder dissolve into page background (fades smoothly in bust mode, lifted in orb mode)
  float bottomDissolve = mix(smoothstep(-0.92, -0.22, p.y), 1.0, u_orbMix);
  float radialOuter = smoothstep(0.98, 0.48, length(p));

  // Fine stippled / halftone grain dissolve right along the organic boundary
  vec2 grainCell = floor(gl_FragCoord.xy / 1.5);
  float stipple = hash21(grainCell);
  float softEdge = smoothstep(0.085, -0.055, formSdf);
  float stippleMask = smoothstep(0.13, -0.02, formSdf + (stipple - 0.5) * 0.095);
  float bodyAlpha = mix(softEdge, stippleMask, 0.42) * bottomDissolve * radialOuter;

  // Soft outer aura / luminescence bloom around the companion
  float aura = exp(-max(formSdf, 0.0) * 7.5) * 0.24 * bottomDissolve * radialOuter;

  // Painterly flowing 3-pigment mineral mesh gradient
  float ft = t * u_flowSpeed;
  vec2 gradUv = p + vec2(sin(ft * 0.55) * 0.16, cos(ft * 0.42) * 0.14);
  float n1 = vnoise(gradUv * 2.4 + vec2(ft * 0.25, -ft * 0.18));
  float n2 = vnoise(gradUv * 3.8 - vec2(ft * 0.2, ft * 0.22));
  float wTop = smoothstep(-0.35, 0.62, p.y + (n1 - 0.5) * 0.45);
  float wMid = smoothstep(-0.65, 0.35, p.x * 0.65 + (n2 - 0.5) * 0.55);

  vec3 pigment = mix(u_colC, u_colB, wMid);
  pigment = mix(pigment, u_colA, wTop * 0.78);

  // Subtle sculptural 3D spherical lighting & subtle harmonic latitude lines in orb mode
  vec2 litCenter = mix(vec2(-0.08, 0.32) + headShift, vec2(-0.08, 0.14), u_orbMix);
  float specGlow = exp(-pow(length(p - litCenter) * 1.9, 2.0)) * 0.22;
  float rimLight = smoothstep(-0.18, 0.02, formSdf) * smoothstep(0.09, -0.02, formSdf) * 0.18;

  // Subtle harmonic orbital contours visible only when melted into quantitative orb mode
  float harmonicRings = (sin(op.y * 22.0 + t * 1.4) * 0.5 + 0.5) * 0.07 * u_orbMix;
  pigment += vec3(specGlow + rimLight + harmonicRings);

  // Fine mineral paper grain across pigment body
  pigment += (stipple - 0.5) * 0.045;
  pigment = clamp(pigment, 0.0, 1.0);

  // 3) Expressive Self-Illuminated Pure-White Eyes (no nose/mouth — pure emotional clarity)
  vec2 eyeBaseCenter = mix(
    vec2(0.0, 0.25) + headShift + vec2(look.x * 0.075, look.y * 0.048),
    vec2(0.0, 0.06) + vec2(look.x * 0.075, look.y * 0.05),
    u_orbMix
  );
  vec2 ep = headRot * (p - eyeBaseCenter);

  // Subtle perspective foreshortening as head turns horizontally
  float eyeSep = mix(0.118, 0.108, u_orbMix);
  float leftScaleX = 1.0 + look.x * 0.12;
  float rightScaleX = 1.0 - look.x * 0.12;
  float openFactor = max(0.07, u_eyeOpen * (1.0 - u_blink * 0.92));

  // Left eye
  vec2 lp = ep - vec2(-eyeSep, 0.0);
  float cL = cos(u_eyeTilt);
  float sL = sin(u_eyeTilt);
  lp = mat2(cL, -sL, sL, cL) * lp;
  float dEyeL = length(lp / vec2(0.056 * leftScaleX, 0.084 * openFactor)) - 1.0;

  // Right eye
  vec2 rp = ep - vec2(eyeSep, 0.0);
  float cR = cos(-u_eyeTilt);
  float sR = sin(-u_eyeTilt);
  rp = mat2(cR, -sR, sR, cR) * rp;
  float dEyeR = length(rp / vec2(0.056 * rightScaleX, 0.084 * openFactor)) - 1.0;

  float dEyes = min(dEyeL, dEyeR);
  float eyeCore = smoothstep(0.16, -0.22, dEyes);
  float eyeGlow = exp(-max(dEyes, 0.0) * 3.8) * 0.42;

  // Compose with true premultiplied alpha transparency (zero opaque disc or square edge!)
  vec3 whiteLum = vec3(0.995, 0.992, 0.985);
  float eyeMask = clamp((eyeCore + eyeGlow) * smoothstep(0.12, -0.02, formSdf), 0.0, 1.0);
  float edgeFade = smoothstep(0.98, 0.72, length(p));
  float totalAlpha = clamp(bodyAlpha + aura * 0.85 + eyeMask, 0.0, 1.0) * edgeFade;
  vec3 col = mix(pigment, whiteLum, eyeMask);

  gl_FragColor = vec4(col * totalAlpha, totalAlpha);
}
`

function themeBgRgb(theme: SonderanceTheme): {
  rgb: [number, number, number]
  hex: string
} {
  if (theme === 'dark') {
    return { rgb: [11 / 255, 16 / 255, 18 / 255], hex: '#0B1012' }
  }
  return { rgb: [242 / 255, 239 / 255, 234 / 255], hex: '#F2EFEA' }
}

function rgbCss(c: [number, number, number], alpha = 1): string {
  return `rgba(${Math.round(c[0] * 255)}, ${Math.round(c[1] * 255)}, ${Math.round(c[2] * 255)}, ${alpha})`
}

function drawFallback2D(
  canvas: HTMLCanvasElement,
  orbMix: number,
  theme: SonderanceTheme,
  feeling: GuideFeeling,
  pointerX: number,
  pointerY: number,
) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const w = canvas.width
  const h = canvas.height
  const pal = GUIDE_PALETTES[theme][feeling]
  const bg = themeBgRgb(theme)

  ctx.clearRect(0, 0, w, h)

  const cx = w * 0.5 + pointerX * w * 0.04
  const cy = h * (orbMix > 0.5 ? 0.48 : 0.39) - pointerY * h * 0.025

  // Soft outer luminous aura
  const auraGrad = ctx.createRadialGradient(cx, cy, w * 0.05, cx, cy, w * 0.44)
  auraGrad.addColorStop(0, rgbCss(pal.colA, 0.36))
  auraGrad.addColorStop(0.55, rgbCss(pal.colB, 0.16))
  auraGrad.addColorStop(1, rgbCss(bg.rgb, 0))
  ctx.fillStyle = auraGrad
  ctx.beginPath()
  ctx.arc(cx, cy, w * 0.44, 0, Math.PI * 2)
  ctx.fill()

  // Painterly body gradient
  const bodyGrad = ctx.createLinearGradient(cx - w * 0.2, h * 0.14, cx + w * 0.2, h * 0.88)
  bodyGrad.addColorStop(0, rgbCss(pal.colA, 0.96))
  bodyGrad.addColorStop(0.52, rgbCss(pal.colB, 0.94))
  bodyGrad.addColorStop(1, rgbCss(pal.colC, 0.25))

  ctx.save()
  ctx.fillStyle = bodyGrad

  if (orbMix > 0.5) {
    // Hovering luminous harmonic orb
    ctx.beginPath()
    ctx.arc(cx, cy, w * 0.24, 0, Math.PI * 2)
    ctx.fill()
  } else {
    // Soft humanoid bust (head + neck + dissolving shoulders)
    ctx.beginPath()
    ctx.ellipse(cx, h * 0.38, w * 0.165, h * 0.2, 0, 0, Math.PI * 2)
    ctx.fill()

    ctx.beginPath()
    ctx.ellipse(cx, h * 0.57, w * 0.072, h * 0.11, 0, 0, Math.PI * 2)
    ctx.fill()

    const shGrad = ctx.createRadialGradient(
      cx,
      h * 0.78,
      w * 0.05,
      cx,
      h * 0.8,
      w * 0.34,
    )
    shGrad.addColorStop(0, rgbCss(pal.colC, 0.72))
    shGrad.addColorStop(0.7, rgbCss(pal.colC, 0.24))
    shGrad.addColorStop(1, rgbCss(bg.rgb, 0))
    ctx.fillStyle = shGrad
    ctx.beginPath()
    ctx.ellipse(cx, h * 0.8, w * 0.3, h * 0.2, 0, 0, Math.PI * 2)
    ctx.fill()
  }

  // Self-illuminated pure-white expressive eyes
  const eyeY = orbMix > 0.5 ? cy - h * 0.01 : h * 0.38 - pointerY * h * 0.02
  const eyeSep = w * 0.058
  const eyeRx = w * 0.028
  const eyeRy = h * 0.042 * pal.eyeOpen

  ctx.shadowColor = 'rgba(255, 255, 255, 0.85)'
  ctx.shadowBlur = Math.max(4, w * 0.035)
  ctx.fillStyle = '#FDFCFA'

  ctx.beginPath()
  ctx.ellipse(cx - eyeSep + pointerX * w * 0.025, eyeY, eyeRx, eyeRy, pal.eyeTilt, 0, Math.PI * 2)
  ctx.fill()

  ctx.beginPath()
  ctx.ellipse(cx + eyeSep + pointerX * w * 0.025, eyeY, eyeRx, eyeRy, -pal.eyeTilt, 0, Math.PI * 2)
  ctx.fill()
  ctx.restore()
}

export function ArchivalGuideCanvas({
  mode,
  theme,
  feeling = 'calm',
  width = 188,
  height = 188,
  interactivePointer = true,
  className,
  testId = 'sentinel-canvas',
}: ArchivalGuideCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const targetOrbRef = useRef<number>(mode === 'sphere' ? 1.0 : 0.0)
  const currentOrbRef = useRef<number>(mode === 'sphere' ? 1.0 : 0.0)
  const themeRef = useRef<SonderanceTheme>(theme)
  const feelingRef = useRef<GuideFeeling>(feeling)
  const targetPtrRef = useRef<{ x: number; y: number }>({ x: 0, y: 0 })
  const curPtrRef = useRef<{ x: number; y: number }>({ x: 0, y: 0 })

  // Smoothly interpolated color & posture state so changes never jump
  const curColorsRef = useRef<{
    colA: [number, number, number]
    colB: [number, number, number]
    colC: [number, number, number]
    eyeOpen: number
    eyeTilt: number
    fringeAmp: number
    flowSpeed: number
  }>({
    ...GUIDE_PALETTES[theme][feeling],
    colA: [...GUIDE_PALETTES[theme][feeling].colA],
    colB: [...GUIDE_PALETTES[theme][feeling].colB],
    colC: [...GUIDE_PALETTES[theme][feeling].colC],
  })

  useEffect(() => {
    targetOrbRef.current = mode === 'sphere' ? 1.0 : 0.0
  }, [mode])

  useEffect(() => {
    themeRef.current = theme
  }, [theme])

  useEffect(() => {
    feelingRef.current = feeling
  }, [feeling])

  // Gentle cursor tracking toward the user's pointer relative to the guide canvas
  useEffect(() => {
    if (!interactivePointer || typeof window === 'undefined') return
    const onPointerMove = (e: PointerEvent) => {
      const el = canvasRef.current
      if (!el) return
      const rect = el.getBoundingClientRect()
      const cx = rect.left + rect.width * 0.5
      const cy = rect.top + rect.height * 0.42
      const dx = (e.clientX - cx) / Math.max(window.innerWidth * 0.35, 220)
      const dy = (cy - e.clientY) / Math.max(window.innerHeight * 0.35, 200)
      targetPtrRef.current = {
        x: Math.max(-1, Math.min(1, dx)),
        y: Math.max(-1, Math.min(1, dy)),
      }
    }
    const onPointerLeave = () => {
      targetPtrRef.current = { x: 0, y: 0 }
    }
    window.addEventListener('pointermove', onPointerMove, { passive: true })
    window.addEventListener('pointerleave', onPointerLeave, { passive: true })
    return () => {
      window.removeEventListener('pointermove', onPointerMove)
      window.removeEventListener('pointerleave', onPointerLeave)
    }
  }, [interactivePointer])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.round(width * dpr)
    canvas.height = Math.round(height * dpr)

    let gl: WebGLRenderingContext | null = null
    try {
      gl = canvas.getContext('webgl', {
        alpha: true,
        antialias: true,
        premultipliedAlpha: true,
        preserveDrawingBuffer: false,
      })
    } catch {
      gl = null
    }

    if (!gl) {
      drawFallback2D(
        canvas,
        targetOrbRef.current,
        themeRef.current,
        feelingRef.current,
        curPtrRef.current.x,
        curPtrRef.current.y,
      )
      return
    }

    const compileShader = (type: number, source: string): WebGLShader | null => {
      if (!gl) return null
      const sh = gl.createShader(type)
      if (!sh) return null
      gl.shaderSource(sh, source)
      gl.compileShader(sh)
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
        gl.deleteShader(sh)
        return null
      }
      return sh
    }

    const vs = compileShader(gl.VERTEX_SHADER, VERTEX_SHADER_SRC)
    const fs = compileShader(gl.FRAGMENT_SHADER, FRAGMENT_SHADER_SRC)
    if (!vs || !fs) {
      drawFallback2D(
        canvas,
        targetOrbRef.current,
        themeRef.current,
        feelingRef.current,
        0,
        0,
      )
      return
    }

    const program = gl.createProgram()
    if (!program) return
    gl.attachShader(program, vs)
    gl.attachShader(program, fs)
    gl.linkProgram(program)
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      gl.deleteProgram(program)
      drawFallback2D(
        canvas,
        targetOrbRef.current,
        themeRef.current,
        feelingRef.current,
        0,
        0,
      )
      return
    }

    gl.useProgram(program)
    const buffer = gl.createBuffer()
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer)
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]),
      gl.STATIC_DRAW,
    )

    const posLoc = gl.getAttribLocation(program, 'a_position')
    gl.enableVertexAttribArray(posLoc)
    gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0)

    const uRes = gl.getUniformLocation(program, 'u_resolution')
    const uTime = gl.getUniformLocation(program, 'u_time')
    const uOrbMix = gl.getUniformLocation(program, 'u_orbMix')
    const uPointer = gl.getUniformLocation(program, 'u_pointer')
    const uBlink = gl.getUniformLocation(program, 'u_blink')
    const uEyeOpen = gl.getUniformLocation(program, 'u_eyeOpen')
    const uEyeTilt = gl.getUniformLocation(program, 'u_eyeTilt')
    const uFringeAmp = gl.getUniformLocation(program, 'u_fringeAmp')
    const uFlowSpeed = gl.getUniformLocation(program, 'u_flowSpeed')
    const uBg = gl.getUniformLocation(program, 'u_bg')
    const uColA = gl.getUniformLocation(program, 'u_colA')
    const uColB = gl.getUniformLocation(program, 'u_colB')
    const uColC = gl.getUniformLocation(program, 'u_colC')

    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    let rafId = 0
    const startTs = performance.now()

    const lerp = (a: number, b: number, k: number) => a + (b - a) * k

    const renderFrame = (now: number) => {
      if (!gl) return
      const damp = prefersReduced ? 1.0 : 0.1
      const elapsed = prefersReduced ? 0.0 : (now - startTs) * 0.001

      currentOrbRef.current = lerp(
        currentOrbRef.current,
        targetOrbRef.current,
        prefersReduced ? 1.0 : 0.11,
      )
      curPtrRef.current.x = lerp(
        curPtrRef.current.x,
        prefersReduced ? 0 : targetPtrRef.current.x,
        0.09,
      )
      curPtrRef.current.y = lerp(
        curPtrRef.current.y,
        prefersReduced ? 0 : targetPtrRef.current.y,
        0.09,
      )

      const targetPal = GUIDE_PALETTES[themeRef.current][feelingRef.current]
      const cur = curColorsRef.current
      for (let i = 0; i < 3; i += 1) {
        cur.colA[i] = lerp(cur.colA[i], targetPal.colA[i], damp)
        cur.colB[i] = lerp(cur.colB[i], targetPal.colB[i], damp)
        cur.colC[i] = lerp(cur.colC[i], targetPal.colC[i], damp)
      }
      cur.eyeOpen = lerp(cur.eyeOpen, targetPal.eyeOpen, damp)
      cur.eyeTilt = lerp(cur.eyeTilt, targetPal.eyeTilt, damp)
      cur.fringeAmp = lerp(cur.fringeAmp, targetPal.fringeAmp, damp)
      cur.flowSpeed = lerp(cur.flowSpeed, targetPal.flowSpeed, damp)

      // Natural subtle blink every ~4.6 seconds (suppressed under reduced motion)
      let blink = 0
      if (!prefersReduced) {
        const cycle = elapsed % 4.6
        if (cycle > 4.42) {
          const u = (cycle - 4.42) / 0.18
          blink = Math.sin(u * Math.PI)
        }
      }

      const bg = themeBgRgb(themeRef.current)
      gl.viewport(0, 0, canvas.width, canvas.height)
      gl.clearColor(0, 0, 0, 0)
      gl.clear(gl.COLOR_BUFFER_BIT)
      gl.uniform2f(uRes, canvas.width, canvas.height)
      gl.uniform1f(uTime, elapsed)
      gl.uniform1f(uOrbMix, currentOrbRef.current)
      gl.uniform2f(uPointer, curPtrRef.current.x, curPtrRef.current.y)
      gl.uniform1f(uBlink, blink)
      gl.uniform1f(uEyeOpen, cur.eyeOpen)
      gl.uniform1f(uEyeTilt, cur.eyeTilt)
      gl.uniform1f(uFringeAmp, cur.fringeAmp)
      gl.uniform1f(uFlowSpeed, cur.flowSpeed)
      if (uBg) gl.uniform3fv(uBg, bg.rgb)
      gl.uniform3fv(uColA, cur.colA)
      gl.uniform3fv(uColB, cur.colB)
      gl.uniform3fv(uColC, cur.colC)
      gl.drawArrays(gl.TRIANGLES, 0, 6)

      if (!prefersReduced) {
        rafId = window.requestAnimationFrame(renderFrame)
      }
    }

    rafId = window.requestAnimationFrame(renderFrame)

    return () => {
      window.cancelAnimationFrame(rafId)
      gl?.deleteBuffer(buffer)
      gl?.deleteProgram(program)
      gl?.deleteShader(vs)
      gl?.deleteShader(fs)
    }
  }, [width, height])

  // Keep 2D fallback / reduced-motion static render in sync on prop changes
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    let hasWebgl: boolean
    try {
      hasWebgl = Boolean(canvas.getContext('webgl'))
    } catch {
      hasWebgl = false
    }
    if (!hasWebgl) {
      drawFallback2D(
        canvas,
        mode === 'sphere' ? 1.0 : 0.0,
        theme,
        feeling,
        curPtrRef.current.x,
        curPtrRef.current.y,
      )
    }
  }, [mode, theme, feeling])

  const paletteMeta = GUIDE_PALETTES[theme][feeling]

  return (
    <canvas
      ref={canvasRef}
      width={width}
      height={height}
      className={className}
      data-testid={testId}
      data-sentinel-mode={mode}
      data-sentinel-theme={theme}
      data-guide-feeling={feeling}
      aria-label={
        mode === 'sphere'
          ? `Archival Guide companion in harmonic bounds orb form (${paletteMeta.label})`
          : `Archival Guide companion in luminous witness bust form (${paletteMeta.label})`
      }
      role="img"
      style={{
        width: `${width}px`,
        height: `${height}px`,
        display: 'block',
        borderRadius: '50%',
      }}
    />
  )
}
