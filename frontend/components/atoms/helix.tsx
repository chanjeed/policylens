"use client";

import { useEffect, useRef } from "react";

// Use the same coordinates for the static illustration and its animated counterpart.
function strand(x: number, sign: number) {
  const angle = x / 56 + 0.4;
  return [x, sign * 77 * Math.cos(angle), sign * 77 * Math.sin(angle)];
}

const rungs = Array.from({ length: 81 }, (_, index) => (index - 40) * 11);
const rails = [1, -1].map((side) => rungs.map((x) => strand(x, side)));

export default function Helix() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const fallback = useRef<SVGSVGElement>(null);

  useEffect(() => {
    const surface = canvas.current!;
    const illustration = fallback.current!;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    let dispose: (() => void) | undefined;
    let active = true;

    async function start() {
      const THREE = await import("three");
      if (!active || reduced.matches || dispose) return;
      const context = surface.getContext("webgl2", { alpha: true });
      if (!context) return;
      const renderer = new THREE.WebGLRenderer({ canvas: surface, context, alpha: true });
      const scene = new THREE.Scene();
      const camera = new THREE.OrthographicCamera(-300, 300, 210, -210, 1, 1000);
      camera.position.z = 500;
      const positions: number[] = [];
      const sizes: number[] = [];
      const colors: number[] = [];
      const cyan = new THREE.Color("#50eaff");
      const lilac = new THREE.Color("#b49bff");

      function point(x: number, y: number, z: number, size: number, color: typeof cyan) {
        positions.push(x, y, z);
        sizes.push(size);
        colors.push(color.r, color.g, color.b);
      }

      for (const side of [-1, 1]) {
        const color = side === 1 ? cyan : lilac;
        for (let x = -450; x <= 450; x += 0.75) {
          const [, y, z] = strand(x, side);
          point(x, y, z, 4, color);
          // A soft cloud of particles around each backbone.
          for (let j = 0; j < 5; j++) {
            const spread = Math.random() ** 2 * 40;
            point(x, y + (Math.random() - 0.5) * spread, z + (Math.random() - 0.5) * spread,
              1 + Math.random() * 5, color);
          }
        }
        for (const x of rungs) {
          const [, y, z] = strand(x, side);
          point(x, y, z, 20, color);
          for (let i = 1; i < 32; i++) point(x, y * i / 32, z * i / 32, 3.5, color);
        }
      }

      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
      geometry.setAttribute("tint", new THREE.Float32BufferAttribute(colors, 3));
      geometry.setAttribute("diameter", new THREE.Float32BufferAttribute(sizes, 1));
      const material = new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: { scaleFactor: { value: 1 } },
        vertexShader: `
          attribute vec3 tint;
          attribute float diameter;
          uniform float scaleFactor;
          varying vec3 glow;
          void main() {
            vec4 p = modelViewMatrix * vec4(position, 1.);
            float depth = smoothstep(-580., -420., p.z);
            glow = tint * (.22 + .78 * depth);
            gl_Position = projectionMatrix * p;
            gl_PointSize = diameter * scaleFactor * (.75 + .45 * depth);
          }
        `,
        fragmentShader: `
          varying vec3 glow;
          void main() {
            vec2 delta = gl_PointCoord - .5;
            float radius = dot(delta, delta);
            gl_FragColor = vec4(glow, exp(-64. * radius) + .14 * exp(-16. * radius));
          }
        `,
      });
      const helix = new THREE.Points(geometry, material);
      helix.rotation.order = "ZXY";
      helix.rotation.z = Math.PI / 6;
      scene.add(helix);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.75));
      const resize = new ResizeObserver(() => {
        const { clientWidth: width, clientHeight: height } = surface;
        if (!width || !height) {
          renderer.setAnimationLoop(null);
          return;
        }
        const scale = Math.min(width / 600, height / 420);
        camera.right = width / (2 * scale);
        camera.left = -camera.right;
        camera.top = height / (2 * scale);
        camera.bottom = -camera.top;
        camera.updateProjectionMatrix();
        material.uniforms.scaleFactor.value = renderer.getPixelRatio() * scale;
        renderer.setSize(width, height, false);
        let last = 0;
        renderer.setAnimationLoop((time) => {
          if (time - last < 32) return;
          last = time;
          helix.rotation.x = time * 0.00014;
          renderer.render(scene, camera);
          if (illustration.style.visibility !== "hidden") {
            surface.style.opacity = "1";
            illustration.style.visibility = "hidden";
          }
        });
      });
      resize.observe(surface);
      dispose = () => {
        surface.style.opacity = "0";
        illustration.style.visibility = "visible";
        resize.disconnect();
        renderer.setAnimationLoop(null);
        geometry.dispose();
        material.dispose();
        renderer.dispose();
        dispose = undefined;
      };
    }

    function update() {
      if (reduced.matches) dispose?.();
      else void start().catch(() => console.warn("Using the static PolicyLens illustration."));
    }
    function stop() { dispose?.(); }
    reduced.addEventListener("change", update);
    surface.addEventListener("webglcontextlost", stop);
    update();
    return () => {
      active = false;
      reduced.removeEventListener("change", update);
      surface.removeEventListener("webglcontextlost", stop);
      stop();
    };
  }, []);

  return (
    <div aria-hidden="true" style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
      <canvas ref={canvas} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", opacity: 0 }} />
      <svg ref={fallback} viewBox="-300 -210 600 420" width="100%" height="100%" style={{ display: "block" }}>
        <g transform="rotate(-30) scale(1 -1)">
          {rails.map((rail, index) => (
            <g key={index} fill={index ? "#b49bff" : "#50eaff"} stroke={index ? "#b49bff" : "#50eaff"}>
              <polyline points={rail.map(([x, y]) => `${x},${y}`).join(" ")} fill="none" strokeWidth="2" />
              {rail.map(([x, y, z]) => (
                <g key={x} opacity={0.65 + z / 230}>
                  <line x1={x} x2={x} y2={y} strokeDasharray="1 2" />
                  <circle cx={x} cy={y} r={3 + z / 80} />
                  <circle cx={x} cy={y} r="9" opacity="0.15" />
                </g>
              ))}
            </g>
          ))}
        </g>
      </svg>
    </div>
  );
}
