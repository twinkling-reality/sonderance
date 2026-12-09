import { useEffect, useRef } from 'react'

export type SentinelMode = 'human' | 'sphere'
export type SonderanceTheme = 'light' | 'dark'

interface SentinelCanvasProps {
  mode: SentinelMode
  theme: SonderanceTheme
  width?: number
  height?: number
}

const VERTEX_SHADER_SRC = `
attribute vec2 a_position;
varying vec2 v_uv;
void main() {
  v_uv = a_position * 0.5 + 0.5;
  gl_Position = vec4(a_position, 0.0, 1.0);
}
`

// Pure WebGL1 (GLSL ES 1.00) 8x8 Bayer ordered dithering shader with smooth dual-mode
// interpolation (mode="human" with 360-degree radial feathered vignette; mode="sphere"
// geometric harmonic field) and theme-aware porcelain/obsidian coloring.
const FRAGMENT_SHADER_SRC = `
precision mediump float;

varying vec2 v_uv;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_modeMix; // 0.0 = sphere, 1.0 = human
uniform vec3 u_bg;
uniform vec3 u_ink;
uniform vec3 u_accent;

float bayer2(vec2 a) {
  vec2 b = floor(mod(a, 2.0));
  return mod(b.x * 2.0 + b.y * 3.0, 4.0) / 4.0;
}

float bayer4(vec2 a) {
  return bayer2(0.5 * a) * 0.25 + bayer2(a);
}

float bayer8(vec2 a) {
  return bayer4(0.5 * a) * 0.25 + bayer2(a);
}

// Smooth minimum for organic archival witness silhouette
float smin(float a, float b, float k) {
  float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
  return mix(b, a, h) - k * h * (1.0 - h);
}

float evalSphereField(vec2 p, float t) {
  float r = length(p);
  float sphereMask = smoothstep(0.76, 0.66, r);
  if (sphereMask <= 0.001) {
    return 0.0;
  }
  float z = sqrt(max(0.0, 0.52 - dot(p, p)));
  vec3 n = normalize(vec3(p, z));
  vec3 lightDir = normalize(vec3(0.45 * cos(t * 0.35) + 0.25, 0.52, 0.72));
  float diff = clamp(dot(n, lightDir), 0.0, 1.0);
  float rim = pow(1.0 - clamp(n.z, 0.0, 1.0), 2.1);

  // Subtle latitude/longitude harmonic contours
  float lat = sin(n.y * 16.0 + t * 0.45) * 0.5 + 0.5;
  float lon = sin(atan(n.x, n.z) * 7.0 - t * 0.32) * 0.5 + 0.5;
  float grid = smoothstep(0.86, 0.98, max(lat, lon)) * 0.32;

  float shade = (1.0 - diff) * 0.62 + rim * 0.38 + grid;
  return clamp(shade * sphereMask, 0.0, 1.0);
}

float evalHumanField(vec2 p, float t) {
  // Calm centered archival human-witness bust silhouette inside 360-degree radial feather
  vec2 headCenter = vec2(0.0, 0.24 + sin(t * 0.5) * 0.012);
  vec2 hp = (p - headCenter) / vec2(0.24, 0.29);
  float dHead = (length(hp) - 1.0) * 0.25;

  vec2 neckCenter = vec2(0.0, -0.05);
  vec2 np = (p - neckCenter) / vec2(0.11, 0.14);
  float dNeck = (length(np) - 1.0) * 0.12;

  vec2 shoulderCenter = vec2(0.0, -0.46);
  vec2 sp = (p - shoulderCenter) / vec2(0.56, 0.38);
  float dShoulders = (length(sp) - 1.0) * 0.42;

  float bodySdf = smin(dHead, smin(dNeck, dShoulders, 0.09), 0.12);
  float bodyMask = smoothstep(0.08, -0.09, bodySdf);

  // Subtle sculptural directional lighting on witness form
  vec2 lightOff = vec2(-0.18, 0.28);
  float formTone = clamp(0.68 - length(p - lightOff) * 0.52, 0.15, 0.92);
  float halo = exp(-pow(length(p - vec2(0.0, 0.08)) * 1.45, 2.0)) * 0.24;

  // 360-degree radial feathered vignette fading completely to 0 before canvas edge
  float radial = length(p);
  float feather360 = smoothstep(0.94, 0.34, radial);

  return clamp((bodyMask * formTone + halo) * feather360, 0.0, 1.0);
}

void main() {
  vec2 p = (v_uv * 2.0 - 1.0);
  p.x *= u_resolution.x / max(u_resolution.y, 1.0);

  float sphereVal = evalSphereField(p, u_time);
  float humanVal = evalHumanField(p, u_time);
  float density = mix(sphereVal, humanVal, u_modeMix);

  // Universal 360-degree outer feather to guarantee zero hard box edge
  float outerFeather = smoothstep(0.98, 0.42, length(p));
  density *= outerFeather;

  float threshold = bayer8(floor(gl_FragCoord.xy / 2.0));
  float dither = step(threshold, density * 0.88);

  // Subtle accent highlight near contour edges
  float contour = smoothstep(0.28, 0.65, density) * (1.0 - smoothstep(0.65, 0.92, density));
  vec3 dotColor = mix(u_ink, u_accent, contour * 0.35);

  vec3 color = mix(u_bg, dotColor, dither * outerFeather * 0.82);
  gl_FragColor = vec4(color, 1.0);
}
`

const BAYER_8X8: readonly (readonly number[])[] = [
  [0, 32, 8, 40, 2, 34, 10, 42],
  [48, 16, 56, 24, 50, 18, 58, 26],
  [12, 44, 4, 36, 14, 46, 6, 38],
  [60, 28, 52, 20, 62, 30, 54, 22],
  [3, 35, 11, 43, 1, 33, 9, 41],
  [51, 19, 59, 27, 49, 17, 57, 25],
  [15, 47, 7, 39, 13, 45, 5, 37],
  [63, 31, 55, 23, 61, 29, 53, 21],
]

function themePalette(theme: SonderanceTheme): {
  bg: [number, number, number]
  ink: [number, number, number]
  accent: [number, number, number]
  bgHex: string
  inkHex: string
} {
  if (theme === 'dark') {
    return {
      bg: [10 / 255, 14 / 255, 18 / 255],
      ink: [237 / 255, 234 / 255, 227 / 255],
      accent: [126 / 255, 192 / 255, 236 / 255],
      bgHex: '#0A0E12',
      inkHex: '#EDEAE3',
    }
  }
  return {
    bg: [243 / 255, 241 / 255, 236 / 255],
    ink: [22 / 255, 26 / 255, 30 / 255],
    accent: [23 / 255, 70 / 255, 103 / 255],
    bgHex: '#F3F1EC',
    inkHex: '#161A1E',
  }
}

function drawFallback2D(
  canvas: HTMLCanvasElement,
  modeMix: number,
  theme: SonderanceTheme,
) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const w = canvas.width
  const h = canvas.height
  const pal = themePalette(theme)
  ctx.fillStyle = pal.bgHex
  ctx.fillRect(0, 0, w, h)
  ctx.fillStyle = pal.inkHex

  const step = 3
  for (let y = 0; y < h; y += step) {
    for (let x = 0; x < w; x += step) {
      const nx = (x / w) * 2 - 1
      const ny = 1 - (y / h) * 2
      const r = Math.hypot(nx, ny)
      if (r > 0.96) continue

      const sphereVal =
        r < 0.72
          ? Math.max(0, 0.75 - Math.hypot(nx - 0.18, ny - 0.22) * 0.72)
          : 0
      const dHead = Math.hypot(nx / 0.24, (ny - 0.24) / 0.29) - 1
      const dShoulders = Math.hypot(nx / 0.56, (ny + 0.46) / 0.38) - 1
      const humanVal =
        dHead < 0 || dShoulders < 0
          ? Math.max(0, 0.72 - r * 0.35)
          : Math.exp(-r * r * 2.2) * 0.2

      const feather = Math.max(0, Math.min(1, (0.96 - r) / 0.55))
      const density = (sphereVal * (1 - modeMix) + humanVal * modeMix) * feather
      const threshold =
        (BAYER_8X8[Math.floor(y / step) % 8][Math.floor(x / step) % 8] + 0.5) / 64
      if (density * 0.88 > threshold) {
        ctx.fillRect(x, y, step - 1, step - 1)
      }
    }
  }
}

export function SentinelCanvas({
  mode,
  theme,
  width = 200,
  height = 200,
}: SentinelCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const targetModeRef = useRef<number>(mode === 'human' ? 1.0 : 0.0)
  const currentModeRef = useRef<number>(mode === 'human' ? 1.0 : 0.0)
  const themeRef = useRef<SonderanceTheme>(theme)

  useEffect(() => {
    targetModeRef.current = mode === 'human' ? 1.0 : 0.0
  }, [mode])

  useEffect(() => {
    themeRef.current = theme
  }, [theme])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return

    let gl: WebGLRenderingContext | null = null
    try {
      gl = canvas.getContext('webgl', {
        alpha: false,
        antialias: false,
        preserveDrawingBuffer: false,
      })
    } catch {
      gl = null
    }

    if (!gl) {
      drawFallback2D(canvas, targetModeRef.current, themeRef.current)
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
      drawFallback2D(canvas, targetModeRef.current, themeRef.current)
      return
    }

    const program = gl.createProgram()
    if (!program) return
    gl.attachShader(program, vs)
    gl.attachShader(program, fs)
    gl.linkProgram(program)
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      gl.deleteProgram(program)
      drawFallback2D(canvas, targetModeRef.current, themeRef.current)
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
    const uModeMix = gl.getUniformLocation(program, 'u_modeMix')
    const uBg = gl.getUniformLocation(program, 'u_bg')
    const uInk = gl.getUniformLocation(program, 'u_ink')
    const uAccent = gl.getUniformLocation(program, 'u_accent')

    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    let rafId = 0
    const startTs = performance.now()

    const renderFrame = (now: number) => {
      if (!gl) return
      const target = targetModeRef.current
      currentModeRef.current += (target - currentModeRef.current) * (prefersReduced ? 1.0 : 0.14)
      const pal = themePalette(themeRef.current)
      const elapsed = prefersReduced ? 0.0 : (now - startTs) * 0.001

      gl.viewport(0, 0, canvas.width, canvas.height)
      gl.uniform2f(uRes, canvas.width, canvas.height)
      gl.uniform1f(uTime, elapsed)
      gl.uniform1f(uModeMix, currentModeRef.current)
      gl.uniform3fv(uBg, pal.bg)
      gl.uniform3fv(uInk, pal.ink)
      gl.uniform3fv(uAccent, pal.accent)
      gl.drawArrays(gl.TRIANGLES, 0, 6)

      rafId = window.requestAnimationFrame(renderFrame)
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

  // Keep 2D fallback updated on prop changes when WebGL isn't active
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
      drawFallback2D(canvas, mode === 'human' ? 1.0 : 0.0, theme)
    }
  }, [mode, theme])

  return (
    <canvas
      ref={canvasRef}
      width={width}
      height={height}
      data-testid="sentinel-canvas"
      data-sentinel-mode={mode}
      data-sentinel-theme={theme}
      aria-label={
        mode === 'human'
          ? 'Feathered 8x8 Bayer human-witness archival field'
          : 'Feathered 8x8 Bayer quantitative identification sphere'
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
