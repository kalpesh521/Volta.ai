import {
  AdditiveBlending,
  BufferGeometry,
  Color,
  Float32BufferAttribute,
  LineDashedMaterial,
  LineLoop,
  LineSegments,
  NormalBlending,
  ShaderMaterial,
} from 'three'

export function createWindowMaterial() {
  return new ShaderMaterial({
    uniforms: {
      uTop: { value: new Color('#FFE08A') },
      uMid: { value: new Color('#FFC72C') },
      uBottom: { value: new Color('#FF6A13') },
      uIntensity: { value: 1.6 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uTop;
      uniform vec3 uMid;
      uniform vec3 uBottom;
      uniform float uIntensity;
      varying vec2 vUv;
      void main() {
        vec3 c = mix(uBottom, uMid, smoothstep(0.0, 0.6, vUv.y));
        c = mix(c, uTop, smoothstep(0.6, 1.0, vUv.y));
        gl_FragColor = vec4(c * uIntensity, 1.0);
      }
    `,
    toneMapped: false,
  })
}

export function createGlowMaterial(color: string, blend: 'additive' | 'normal') {
  return new ShaderMaterial({
    uniforms: { uColor: { value: new Color(color) }, uOpacity: { value: 1 } },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      uniform float uOpacity;
      varying vec2 vUv;
      void main() {
        float d = distance(vUv, vec2(0.5));
        float a = smoothstep(0.5, 0.0, d);
        gl_FragColor = vec4(uColor, a * a * uOpacity);
      }
    `,
    transparent: true,
    depthWrite: false,
    blending: blend === 'additive' ? AdditiveBlending : NormalBlending,
    toneMapped: false,
  })
}

export function createDashedSegments(points: readonly number[], material: LineDashedMaterial, loop = false) {
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new Float32BufferAttribute(points, 3))
  const line = loop ? new LineLoop(geometry, material) : new LineSegments(geometry, material)
  line.computeLineDistances()
  return line
}
