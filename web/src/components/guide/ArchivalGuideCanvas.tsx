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

// Pure WebGL1 (GLSL ES 1.00) sculpted volumetric companion shader inspired directly by
// @joshkim456's crisp egg/capsule head + slender tapered neck, silky translucent 3D color
// fields, delicate fine micro-fuzz ONLY on the outer rim, expressive glowing pure-white
// 3D-tracked eyes, and smooth melt into a clean luminous sphere when thinking.
// Renders with true premultiplied transparent alpha so it floats cleanly over any surface.
const FRAGMENT_SHADER_SRC = `
precision mediump float;

varying vec2 v_uv;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_orbMix;      // 0.0 = sculpted head + slender neck, 1.0 = clean luminous sphere
uniform vec2 u_pointer;      // normalized pointer look offset (-1..1)
uniform float u_blink;       // 0.0 = open, 1.0 = closed
uniform float u_eyeOpen;     // vertical eye openness
uniform float u_eyeTilt;     // subtle emotional tilt
uniform float u_eyeSmile;    // warm bottom crescent curve
uniform float u_fringeAmp;   // fine wispy rim hair amplitude
uniform float u_flowSpeed;   // gentle internal color drift speed
uniform vec3 u_colA;
uniform vec3 u_colB;
uniform vec3 u_colC;
uniform float u_isDark;

float hash21(vec2 p) {
  p = fract(p * vec2(127.1, 311.7));
  p += dot(p, p + 34.5);
  return fract(p.x * p.y);
}

float smin(float a, float b, float k) {
  float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
  return mix(b, a, h) - k * h * (1.0 - h);
}

// Sculpted warm oval-capsule head (gentle organic cheek fullness, soft chin — true @joshkim456 proportion)
float sdSculptedHead(vec2 p) {
  float taper = 1.0 + clamp(p.y * 0.08, -0.05, 0.07);
  vec2 q = vec2(p.x / (0.41 * taper), p.y / 0.45);
  return (length(q) - 1.0) * 0.40;
}

// Clean proportional neck smoothly meeting the chin and ending cleanly at a soft rounded hem
float sdSlenderNeck(vec2 p) {
  vec2 d = abs(p) - vec2(0.185, 0.25);
  return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0) - 0.04;
}

void main() {
  vec2 p = v_uv * 2.0 - 1.0;
  p.x *= u_resolution.x / max(u_resolution.y, 1.0);

  float t = u_time;
  float breath = sin(t * 1.35) * 0.015;
  vec2 look = clamp(u_pointer, vec2(-1.0), vec2(1.0));

  // Subtle responsive 3D head sway & tilt toward reader's cursor
  vec2 headCenter = vec2(look.x * 0.055, 0.14 + look.y * 0.035 + breath);
  float tiltAngle = -look.x * 0.085;
  float ca = cos(tiltAngle);
  float sa = sin(tiltAngle);
  mat2 headRot = mat2(ca, -sa, sa, ca);

  vec2 hp = headRot * (p - headCenter);
  float dHead = sdSculptedHead(hp);

  vec2 np = p - vec2(look.x * 0.02, -0.30 + breath * 0.45);
  float dNeck = sdSlenderNeck(np);

  // Smooth anatomical join between head and neck, clipped softly at neck hem
  float bustSdf = smin(dHead, dNeck, 0.15);
  float neckCut = -0.60 - p.y; // > 0 below neck hem
  bustSdf = max(bustSdf, neckCut);

  // Smooth clean luminous pearl sphere when thinking (NO spiky jagged amoeba!)
  vec2 op = p - vec2(look.x * 0.045, 0.02 + sin(t * 1.7) * 0.026);
  float orbSdf = length(op) - 0.48;

  float formSdf = mix(bustSdf, orbSdf, u_orbMix);

  // Delicate high-frequency micro-fuzz strands ONLY at the outer boundary (like fine luminous velvet)
  float ang = atan(p.y - headCenter.y * (1.0 - u_orbMix), p.x - headCenter.x * (1.0 - u_orbMix));
  float fineStrand = sin(ang * 64.0 + t * 1.4) * 0.5 + 0.5;
  float medStrand = sin(ang * 31.0 - t * 0.9) * 0.5 + 0.5;
  float grain = hash21(floor(v_uv * u_resolution * 0.85));
  float fuzzReach = (u_fringeAmp + 0.014) * (0.45 + 0.55 * fineStrand * medStrand) * (0.65 + 0.35 * grain);
  float fuzzGate = mix(smoothstep(-0.56, -0.32, p.y), 1.0, u_orbMix);

  // Crisp inner silhouette + ultra-delicate outer velvet micro-halo
  float coreAlpha = 1.0 - smoothstep(-0.014, 0.022, formSdf);
  float rimFuzz = (1.0 - smoothstep(0.0, max(0.016, fuzzReach), formSdf)) * smoothstep(-0.025, 0.014, formSdf) * 0.58 * fuzzGate;
  float shapeAlpha = clamp(coreAlpha + rimFuzz, 0.0, 1.0);

  // Clean soft-bottom fade at the base of the neck
  float hemFade = mix(smoothstep(-0.63, -0.49, p.y), 1.0, u_orbMix);
  shapeAlpha *= hemFade;

  if (shapeAlpha < 0.004) {
    gl_FragColor = vec4(0.0);
    return;
  }

  // True 3D spherical normal estimation for sculptural silk shading
  vec2 centerRef = mix(headCenter, vec2(look.x * 0.045, 0.02), u_orbMix);
  vec2 rel = (p - centerRef) / mix(vec2(0.45, 0.56), vec2(0.50, 0.50), u_orbMix);
  float r2 = clamp(dot(rel, rel), 0.0, 0.98);
  vec3 N = normalize(vec3(rel.x, rel.y, sqrt(max(0.02, 1.0 - r2))));

  // Silky 3-zone luminous multi-hue pigment field (flowing smoothly across 3D form)
  float driftX = sin(t * u_flowSpeed * 0.7) * 0.14;
  float driftY = cos(t * u_flowSpeed * 0.55) * 0.10;
  float topMask = smoothstep(-0.18, 0.65, p.y + driftY + rel.x * 0.16);
  float lowMask = smoothstep(0.05, -0.58, p.y - driftY * 0.5);

  vec3 baseCol = mix(u_colB, u_colA, topMask);
  baseCol = mix(baseCol, u_colC, lowMask * (1.0 - u_orbMix * 0.45));

  // Subtle pearlescent side-bloom highlight
  float sideBloom = smoothstep(-0.4, 0.75, -rel.x * 0.65 + rel.y * 0.55 + driftX);
  vec3 highlightCol = mix(baseCol, vec3(1.0, 0.99, 0.97), 0.34);
  vec3 col = mix(baseCol, highlightCol, sideBloom * 0.45);

  // Crisp studio 3D lighting: soft key light top-left + smooth subsurface shadow + airy Fresnel rim
  vec3 L = normalize(vec3(-0.42 + look.x * 0.18, 0.58 + look.y * 0.14, 0.72));
  float diff = dot(N, L) * 0.5 + 0.5;
  float wrapShade = mix(0.84, 1.12, smoothstep(0.12, 0.92, diff));
  col *= wrapShade;

  // Soft translucent rim radiance
  float fresnel = pow(1.0 - max(N.z, 0.0), 2.4);
  col = mix(col, mix(u_colA, vec3(1.0), 0.55), fresnel * mix(0.28, 0.42, u_isDark));

  // Slight crisp specular sheen on upper dome
  vec3 H = normalize(L + vec3(0.0, 0.0, 1.0));
  float spec = pow(max(dot(N, H), 0.0), 18.0) * 0.16;
  col += vec3(spec);

  // Expressive pure-white glowing 3D-projected eyes tracking the cursor!
  vec2 eyeLook = vec2(look.x * 0.115, look.y * 0.075);
  vec2 faceOrigin = mix(headCenter + vec2(0.0, 0.01), vec2(look.x * 0.045, 0.02), u_orbMix) + eyeLook;
  vec2 ep = headRot * (p - faceOrigin);

  // Natural 3D foreshortening as character glances left/right
  float leftScale = 1.0 - clamp(look.x * 0.14, -0.14, 0.16);
  float rightScale = 1.0 + clamp(look.x * 0.14, -0.16, 0.14);
  float eyeSep = mix(0.148, 0.132, u_orbMix);
  float eyeH = mix(0.112, 0.092, u_orbMix) * u_eyeOpen * max(0.08, 1.0 - u_blink * 0.94);
  float eyeW = mix(0.068, 0.060, u_orbMix);

  // Subtle symmetric emotional eye tilt
  float ct = cos(u_eyeTilt);
  float st = sin(u_eyeTilt);
  vec2 le = ep - vec2(-eyeSep, 0.0);
  le = mat2(ct, -st, st, ct) * le;
  vec2 re = ep - vec2(eyeSep, 0.0);
  re = mat2(ct, st, -st, ct) * re;

  float dEyeL = length(vec2(le.x / (eyeW * leftScale), le.y / eyeH)) - 1.0;
  float dEyeR = length(vec2(re.x / (eyeW * rightScale), re.y / eyeH)) - 1.0;

  // Optional warm gentle lower-lid smile crescent (active on calm/listening/verified)
  if (u_eyeSmile > 0.01 && u_blink < 0.4) {
    float smileCutL = -(le.y + eyeH * (0.95 - u_eyeSmile * 1.45) - (le.x * le.x) * 8.5);
    float smileCutR = -(re.y + eyeH * (0.95 - u_eyeSmile * 1.45) - (re.x * re.x) * 8.5);
    dEyeL = max(dEyeL, smileCutL * 4.5);
    dEyeR = max(dEyeR, smileCutR * 4.5);
  }

  float eyeMaskL = 1.0 - smoothstep(-0.14, 0.12, dEyeL);
  float eyeMaskR = 1.0 - smoothstep(-0.14, 0.12, dEyeR);
  float eyeCore = clamp(eyeMaskL + eyeMaskR, 0.0, 1.0);
  float eyeGlow = (exp(-max(dEyeL, 0.0) * 3.4) + exp(-max(dEyeR, 0.0) * 3.4)) * 0.22;

  // Keep eyes cleanly inside the core volume
  float eyeVis = coreAlpha * (1.0 - u_orbMix * 0.12);
  col = mix(col, vec3(1.0, 1.0, 1.0), clamp(eyeCore * 0.98 + eyeGlow * 0.35, 0.0, 1.0) * eyeVis);

  // Subtle ambient drop glow only around outer rim in dark mode
  col = clamp(col, 0.0, 1.0);
  gl_FragColor = vec4(col * shapeAlpha, shapeAlpha);
}
`

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t
}

function rgbStr(c: [number, number, number], alpha = 1): string {
  return `rgba(${Math.round(c[0] * 255)}, ${Math.round(c[1] * 255)}, ${Math.round(c[2] * 255)}, ${alpha})`
}

/**
 * Crisp sculpted 2D Canvas fallback matching the WebGL silhouette & shading so
 * non-WebGL / software-rendered environments look equally sharp and refined.
 */
function drawSculpted2DFallback(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  orbMix: number,
  pointerX: number,
  pointerY: number,
  blink: number,
  theme: SonderanceTheme,
  feeling: GuideFeeling,
  timeSec: number,
) {
  const pal = GUIDE_PALETTES[theme][feeling]
  ctx.clearRect(0, 0, w, h)

  const cx = w * 0.5 + pointerX * w * 0.026
  const breath = Math.sin(timeSec * 1.35) * h * 0.008
  const headCy = h * lerp(0.41, 0.5, orbMix) + pointerY * h * 0.018 + breath
  const headRx = w * lerp(0.245, 0.305, orbMix)
  const headRy = h * lerp(0.285, 0.305, orbMix)

  ctx.save()

  // Subtle soft luminous rim aura
  const auraGrad = ctx.createRadialGradient(
    cx,
    headCy,
    headRx * 0.72,
    cx,
    headCy,
    headRx * 1.38,
  )
  auraGrad.addColorStop(0, rgbStr(pal.colA, theme === 'dark' ? 0.24 : 0.14))
  auraGrad.addColorStop(1, rgbStr(pal.colA, 0))
  ctx.fillStyle = auraGrad
  ctx.beginPath()
  ctx.arc(cx, headCy, headRx * 1.38, 0, Math.PI * 2)
  ctx.fill()

  // Build unified sculpted head + slender neck path (ZERO wide shoulders!)
  const bodyGrad = ctx.createLinearGradient(
    cx - headRx * 0.6,
    headCy - headRy,
    cx + headRx * 0.5,
    h * 0.86,
  )
  bodyGrad.addColorStop(0, rgbStr(pal.colA, 1))
  bodyGrad.addColorStop(0.55, rgbStr(pal.colB, 1))
  bodyGrad.addColorStop(1, rgbStr(pal.colC, 1))

  if (orbMix < 0.92) {
    const neckAlpha = 1 - orbMix
    const neckW = w * 0.105 * (1 - orbMix * 0.35)
    const neckTop = headCy + headRy * 0.62
    const neckBot = h * 0.84

    ctx.save()
    ctx.globalAlpha = neckAlpha
    const neckGrad = ctx.createLinearGradient(cx, neckTop, cx, neckBot)
    neckGrad.addColorStop(0, rgbStr(pal.colB, 0.98))
    neckGrad.addColorStop(0.75, rgbStr(pal.colC, 0.92))
    neckGrad.addColorStop(1, rgbStr(pal.colC, 0))
    ctx.fillStyle = neckGrad
    ctx.beginPath()
    ctx.moveTo(cx - neckW * 1.15, neckTop)
    ctx.quadraticCurveTo(cx - neckW * 0.92, (neckTop + neckBot) * 0.5, cx - neckW, neckBot)
    ctx.lineTo(cx + neckW, neckBot)
    ctx.quadraticCurveTo(cx + neckW * 0.92, (neckTop + neckBot) * 0.5, cx + neckW * 1.15, neckTop)
    ctx.closePath()
    ctx.fill()
    ctx.restore()
  }

  // Sculpted egg/capsule head (or clean smooth pearl sphere)
  ctx.fillStyle = bodyGrad
  ctx.beginPath()
  ctx.ellipse(cx, headCy, headRx, headRy, -pointerX * 0.06, 0, Math.PI * 2)
  ctx.fill()

  // Studio 3D highlight dome top-left
  const specGrad = ctx.createRadialGradient(
    cx - headRx * 0.32,
    headCy - headRy * 0.36,
    headRx * 0.05,
    cx - headRx * 0.18,
    headCy - headRy * 0.2,
    headRx * 1.05,
  )
  specGrad.addColorStop(0, 'rgba(255, 255, 255, 0.44)')
  specGrad.addColorStop(0.55, 'rgba(255, 255, 255, 0.08)')
  specGrad.addColorStop(1, 'rgba(255, 255, 255, 0)')
  ctx.fillStyle = specGrad
  ctx.beginPath()
  ctx.ellipse(cx, headCy, headRx, headRy, -pointerX * 0.06, 0, Math.PI * 2)
  ctx.fill()

  // Crisp glowing pure-white expressive eyes with cursor parallax & blink
  const eyeOffsetX = pointerX * w * 0.058
  const eyeOffsetY = pointerY * h * 0.035
  const eyeSep = w * lerp(0.086, 0.076, orbMix)
  const eyeRx = w * lerp(0.036, 0.031, orbMix)
  const eyeRy = Math.max(
    1.2,
    h * lerp(0.062, 0.050, orbMix) * pal.eyeOpen * (1 - blink * 0.92),
  )

  ctx.save()
  ctx.shadowColor = 'rgba(255, 255, 255, 0.72)'
  ctx.shadowBlur = 7
  ctx.fillStyle = '#FFFFFF'

  ctx.beginPath()
  ctx.ellipse(
    cx - eyeSep + eyeOffsetX,
    headCy + eyeOffsetY,
    eyeRx * (1 - pointerX * 0.12),
    eyeRy,
    pal.eyeTilt,
    0,
    Math.PI * 2,
  )
  ctx.fill()

  ctx.beginPath()
  ctx.ellipse(
    cx + eyeSep + eyeOffsetX,
    headCy + eyeOffsetY,
    eyeRx * (1 + pointerX * 0.12),
    eyeRy,
    -pal.eyeTilt,
    0,
    Math.PI * 2,
  )
  ctx.fill()
  ctx.restore()

  ctx.restore()
}

export function ArchivalGuideCanvas({
  mode,
  theme,
  feeling = 'calm',
  width = 128,
  height = 148,
  interactivePointer = true,
  className = '',
  testId = 'sentinel-canvas',
}: ArchivalGuideCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const targetOrbRef = useRef<number>(mode === 'sphere' ? 1 : 0)
  const themeRef = useRef<SonderanceTheme>(theme)
  const feelingRef = useRef<GuideFeeling>(feeling)
  const pointerTargetRef = useRef<{ x: number; y: number }>({ x: 0, y: 0 })

  useEffect(() => {
    targetOrbRef.current = mode === 'sphere' ? 1 : 0
  }, [mode])

  useEffect(() => {
    themeRef.current = theme
  }, [theme])

  useEffect(() => {
    feelingRef.current = feeling
  }, [feeling])

  useEffect(() => {
    if (!interactivePointer) return
    const onMove = (e: PointerEvent) => {
      const el = canvasRef.current
      if (!el) return
      const rect = el.getBoundingClientRect()
      if (rect.width <= 0 || rect.height <= 0) return
      const cx = rect.left + rect.width * 0.5
      const cy = rect.top + rect.height * 0.5
      const nx = Math.max(-1, Math.min(1, (e.clientX - cx) / 360))
      const ny = Math.max(-1, Math.min(1, -(e.clientY - cy) / 320))
      pointerTargetRef.current = { x: nx, y: ny }
    }
    const onLeave = () => {
      pointerTargetRef.current = { x: 0, y: 0 }
    }
    window.addEventListener('pointermove', onMove, { passive: true })
    window.addEventListener('pointerleave', onLeave)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerleave', onLeave)
    }
  }, [interactivePointer])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.round(width * dpr)
    canvas.height = Math.round(height * dpr)

    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    let gl: WebGLRenderingContext | null = null
    try {
      gl = canvas.getContext('webgl', {
        antialias: true,
        alpha: true,
        premultipliedAlpha: true,
        powerPreference: 'low-power',
      })
    } catch {
      gl = null
    }

    let ctx2d: CanvasRenderingContext2D | null = null
    if (!gl) {
      try {
        ctx2d = canvas.getContext('2d')
      } catch {
        ctx2d = null
      }
    }

    let program: WebGLProgram | null = null
    let buffer: WebGLBuffer | null = null
    let uniforms: Record<string, WebGLUniformLocation | null> = {}

    if (gl) {
      const compile = (type: number, src: string): WebGLShader | null => {
        if (!gl) return null
        const shader = gl.createShader(type)
        if (!shader) return null
        gl.shaderSource(shader, src)
        gl.compileShader(shader)
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
          gl.deleteShader(shader)
          return null
        }
        return shader
      }
      const vs = compile(gl.VERTEX_SHADER, VERTEX_SHADER_SRC)
      const fs = compile(gl.FRAGMENT_SHADER, FRAGMENT_SHADER_SRC)
      if (vs && fs) {
        program = gl.createProgram()
        if (program) {
          gl.attachShader(program, vs)
          gl.attachShader(program, fs)
          gl.linkProgram(program)
          if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
            gl.deleteProgram(program)
            program = null
          }
        }
        gl.deleteShader(vs)
        gl.deleteShader(fs)
      }

      if (program) {
        buffer = gl.createBuffer()
        gl.bindBuffer(gl.ARRAY_BUFFER, buffer)
        gl.bufferData(
          gl.ARRAY_BUFFER,
          new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]),
          gl.STATIC_DRAW,
        )
        const posLoc = gl.getAttribLocation(program, 'a_position')
        gl.enableVertexAttribArray(posLoc)
        gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0)

        uniforms = {
          u_resolution: gl.getUniformLocation(program, 'u_resolution'),
          u_time: gl.getUniformLocation(program, 'u_time'),
          u_orbMix: gl.getUniformLocation(program, 'u_orbMix'),
          u_pointer: gl.getUniformLocation(program, 'u_pointer'),
          u_blink: gl.getUniformLocation(program, 'u_blink'),
          u_eyeOpen: gl.getUniformLocation(program, 'u_eyeOpen'),
          u_eyeTilt: gl.getUniformLocation(program, 'u_eyeTilt'),
          u_eyeSmile: gl.getUniformLocation(program, 'u_eyeSmile'),
          u_fringeAmp: gl.getUniformLocation(program, 'u_fringeAmp'),
          u_flowSpeed: gl.getUniformLocation(program, 'u_flowSpeed'),
          u_colA: gl.getUniformLocation(program, 'u_colA'),
          u_colB: gl.getUniformLocation(program, 'u_colB'),
          u_colC: gl.getUniformLocation(program, 'u_colC'),
          u_isDark: gl.getUniformLocation(program, 'u_isDark'),
        }
      }
    }

    const startTime = performance.now()
    const initPal = GUIDE_PALETTES[themeRef.current][feelingRef.current]
    let currentOrb = targetOrbRef.current
    let curPtrX = 0
    let curPtrY = 0
    const curColA: [number, number, number] = [...initPal.colA]
    const curColB: [number, number, number] = [...initPal.colB]
    const curColC: [number, number, number] = [...initPal.colC]
    let curEyeOpen = initPal.eyeOpen
    let curEyeTilt = initPal.eyeTilt
    let curEyeSmile = initPal.eyeSmile
    let curFringe = initPal.fringeAmp
    let curFlow = initPal.flowSpeed
    let curIsDark = themeRef.current === 'dark' ? 1 : 0
    let rafId = 0
    let disposed = false

    const renderFrame = (now: number) => {
      if (disposed) return
      const tSec = prefersReduced ? 0.8 : (now - startTime) * 0.001
      const k = prefersReduced ? 1 : 0.095
      const pal = GUIDE_PALETTES[themeRef.current][feelingRef.current]

      currentOrb = lerp(currentOrb, targetOrbRef.current, k)
      curPtrX = lerp(curPtrX, pointerTargetRef.current.x, prefersReduced ? 1 : 0.12)
      curPtrY = lerp(curPtrY, pointerTargetRef.current.y, prefersReduced ? 1 : 0.12)
      curEyeOpen = lerp(curEyeOpen, pal.eyeOpen, k)
      curEyeTilt = lerp(curEyeTilt, pal.eyeTilt, k)
      curEyeSmile = lerp(curEyeSmile, pal.eyeSmile, k)
      curFringe = lerp(curFringe, pal.fringeAmp, k)
      curFlow = lerp(curFlow, pal.flowSpeed, k)
      curIsDark = lerp(curIsDark, themeRef.current === 'dark' ? 1 : 0, k)

      for (let i = 0; i < 3; i += 1) {
        curColA[i] = lerp(curColA[i], pal.colA[i], k)
        curColB[i] = lerp(curColB[i], pal.colB[i], k)
        curColC[i] = lerp(curColC[i], pal.colC[i], k)
      }

      // Natural calm blink every ~4.6 seconds
      const blinkCycle = tSec % 4.6
      const blink =
        !prefersReduced && blinkCycle > 4.44
          ? Math.sin(((blinkCycle - 4.44) / 0.16) * Math.PI)
          : 0

      if (gl && program) {
        gl.viewport(0, 0, canvas.width, canvas.height)
        gl.clearColor(0, 0, 0, 0)
        gl.clear(gl.COLOR_BUFFER_BIT)
        gl.useProgram(program)
        gl.uniform2f(uniforms.u_resolution, canvas.width, canvas.height)
        gl.uniform1f(uniforms.u_time, tSec)
        gl.uniform1f(uniforms.u_orbMix, currentOrb)
        gl.uniform2f(uniforms.u_pointer, curPtrX, curPtrY)
        gl.uniform1f(uniforms.u_blink, blink)
        gl.uniform1f(uniforms.u_eyeOpen, curEyeOpen)
        gl.uniform1f(uniforms.u_eyeTilt, curEyeTilt)
        gl.uniform1f(uniforms.u_eyeSmile, curEyeSmile)
        gl.uniform1f(uniforms.u_fringeAmp, curFringe)
        gl.uniform1f(uniforms.u_flowSpeed, curFlow)
        gl.uniform3f(uniforms.u_colA, curColA[0], curColA[1], curColA[2])
        gl.uniform3f(uniforms.u_colB, curColB[0], curColB[1], curColB[2])
        gl.uniform3f(uniforms.u_colC, curColC[0], curColC[1], curColC[2])
        gl.uniform1f(uniforms.u_isDark, curIsDark)
        gl.drawArrays(gl.TRIANGLES, 0, 6)
      } else if (ctx2d) {
        ctx2d.save()
        ctx2d.scale(dpr, dpr)
        drawSculpted2DFallback(
          ctx2d,
          width,
          height,
          currentOrb,
          curPtrX,
          curPtrY,
          blink,
          themeRef.current,
          feelingRef.current,
          tSec,
        )
        ctx2d.restore()
      }

      if (!prefersReduced) {
        rafId = window.requestAnimationFrame(renderFrame)
      }
    }

    rafId = window.requestAnimationFrame(renderFrame)

    return () => {
      disposed = true
      if (rafId) window.cancelAnimationFrame(rafId)
      if (gl && program) gl.deleteProgram(program)
      if (gl && buffer) gl.deleteBuffer(buffer)
    }
  }, [width, height])

  return (
    <canvas
      ref={canvasRef}
      width={width}
      height={height}
      aria-hidden="true"
      data-testid={testId}
      data-sentinel-mode={mode}
      data-guide-feeling={feeling}
      className={`archival-guide-canvas ${className}`.trim()}
      style={{ width, height, display: 'block' }}
    />
  )
}
