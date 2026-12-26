"""Rendu 3D local. L’image et les identifiants visibles utilisent le même tampon de profondeur."""

import sys

import numpy as np

from .studio import api

VERTEX = """#version 330
in vec3 position;
in vec4 color;
in vec3 offset;
in vec2 angle;
in vec3 tint;
in float number;
uniform mat3 axes;
uniform vec3 scale;
uniform vec2 pan;
out vec3 viewpoint;
flat out vec4 paint;
flat out float part;
void main(){
    vec3 rotated=vec3(dot(angle,position.xz),position.y,dot(angle,position.zx*vec2(1,-1)));
    viewpoint=axes*(rotated+offset);
    gl_Position=vec4(viewpoint*scale+vec3(pan,0),1);
    paint=tint.r<0 ? color : vec4(tint,1);
    part=number;
}
"""

FRAGMENT = """#version 330
in vec3 viewpoint;
flat in vec4 paint;
flat in float part;
uniform sampler2D first;
uniform bool peel;
layout(location=0) out vec4 pixel;
layout(location=1) out float owner;
void main(){
    if(peel && texelFetch(first,ivec2(gl_FragCoord.xy),0).r==part) discard;
    vec3 n=normalize(cross(dFdx(viewpoint),dFdy(viewpoint)));
    if(n.z>0.) n=-n;
    vec3 light=normalize(vec3(-.38,-.78,-.51));
    float diffuse=.57+.48*max(dot(light,n),0.)+.08*max(-n.z,0.);
    float shine=.21*pow(max(dot(n,normalize(light+vec3(0,0,-1))),0.),28.);
    pixel=vec4(paint.rgb*diffuse+shine+.026,paint.a);
    owner=part;
}
"""
QUAD = """#version 330
void main(){
    vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
    gl_Position=vec4(p*2.-1.,0.,1.);
}
"""
FINISH = """#version 330
uniform sampler2D surface;
uniform sampler2D ids;
uniform sampler2D depths;
uniform sampler2D behind;
uniform sampler2D backids;
uniform float transparency;
uniform float jump;
out vec4 rgba;
void main(){
    ivec2 p=ivec2(gl_FragCoord.xy);
    ivec2 hi=textureSize(ids,0)-1;
    float id=texelFetch(ids,p,0).r;
    vec3 bg=mix(vec3(.972,.984,.991),vec3(.864,.903,.924),float(p.y)/float(hi.y));
    if(id==0.){
        float shade=0.;
        for(int i=-2;i<=2;++i) for(int j=-2;j<=2;++j){
            if(texelFetch(ids,clamp(p+ivec2(i*3-3,j*3-8),ivec2(0),hi),0).r>0.) shade+=.004;
        }
        rgba=vec4(bg-shade,1);
        return;
    }
    vec4 front=texelFetch(surface,p,0);
    float rear=texelFetch(backids,p,0).r;
    vec3 base=rear==0. ? bg : texelFetch(behind,p,0).rgb;
    float alpha=front.a*(1.-transparency);
    vec3 result=mix(base,front.rgb,alpha);
    float d=texelFetch(depths,p,0).r;
    float line=0.;
    for(int i=0;i<2;++i){
        ivec2 q=min(p+ivec2(i,1-i),hi);
        if(id!=texelFetch(ids,q,0).r) line=.52;
        else if(abs(d-texelFetch(depths,q,0).r)>jump) line=max(line,.24);
        if(transparency>0. && rear!=texelFetch(backids,q,0).r) line=max(line,.32);
    }
    rgba=vec4(mix(result,vec3(.06,.13,.18),line),1);
}
"""


class Renderer:
    """OpenGL hors écran, maillages partagés et une instance par placement."""

    name = "OpenGL"

    def __init__(self):
        import moderngl as gl

        self.ctx = gl.create_standalone_context(
            require=330, **({"backend": "egl"} if sys.platform == "linux" else {})
        )
        self.program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.finish = self.ctx.program(vertex_shader=QUAD, fragment_shader=FINISH)
        self.quad = self.ctx.vertex_array(self.finish, [])
        self.items = {}
        self.size = None
        self.targets = []
        self.blank = self.ctx.texture((1, 1), 1, dtype="f4")

    def resize(self, size):
        if self.size == size:
            return
        for obj in self.targets:
            obj.release()
        self.targets = []
        self.size = size

        def layer():
            rgb = self.ctx.texture(size, 4)
            ids = self.ctx.texture(size, 1, dtype="f4")
            depth = self.ctx.depth_texture(size)
            depth.compare_func = ""
            fb = self.ctx.framebuffer([rgb, ids], depth)
            self.targets.extend((fb, rgb, ids, depth))
            return fb

        self.front = layer()
        self.back = layer()
        self.image = self.ctx.simple_framebuffer(size, components=4)
        self.targets.append(self.image)

    def geometry(self, key, mesh, count):
        if key not in self.items:
            vertices = np.column_stack(
                (mesh.triangles.reshape(-1, 3), np.repeat(mesh.colors, 3, axis=0))
            ).astype("f4")
            buf = self.ctx.buffer(vertices)
            instances = self.ctx.buffer(reserve=36 * count, dynamic=True)
            vao = self.ctx.vertex_array(
                self.program,
                [
                    (buf, "3f 4f", "position", "color"),
                    (instances, "3f 2f 3f 1f /i", "offset", "angle", "tint", "number"),
                ],
            )
            self.items[key] = (vao, instances, buf)
        vao, instances, _ = self.items[key]
        if instances.size < count * 36:
            instances.orphan(count * 36)
        return vao, instances

    def draw(self, frame, transparent):
        import moderngl as gl

        self.resize(frame.size)
        w, h = frame.size
        self.program["axes"].write(frame.axes.T.copy())
        self.program["scale"].value = (
            2 * frame.scale / w,
            2 * frame.scale / h,
            1 / frame.depth,
        )
        self.program["pan"].value = tuple(frame.pan * 2 / [w, h])
        self.ctx.enable_only(gl.DEPTH_TEST)
        draw = []
        peel = transparent
        for key, batch in frame.batches.items():
            mesh = frame.scene.meshes[key]
            peel = peel or bool(np.any(mesh.colors[:, 3] < 0.999))
            vao, instances = self.geometry(key, mesh, len(batch))
            instances.write(np.array(batch, dtype="f4"))
            draw.append((vao, len(batch)))
        for back, target in enumerate((self.front, self.back)):
            target.use()
            target.clear()
            if back and not peel:
                continue
            self.program["peel"].value = bool(back)
            (self.front.color_attachments[1] if back else self.blank).use(0)
            for vao, count in draw:
                vao.render(instances=count)
        self.ctx.enable_only(0)
        self.image.use()
        textures = [
            *self.front.color_attachments,
            self.front.depth_attachment,
            *self.back.color_attachments,
        ]
        for i, (name, tex) in enumerate(
            zip(
                ("surface", "ids", "depths", "behind", "backids"), textures, strict=True
            )
        ):
            self.finish[name].value = i
            tex.use(i)
        self.finish["transparency"].value = 0.63 if transparent else 0
        self.finish["jump"].value = max(6, 4 / frame.scale) / (2 * frame.depth)
        self.quad.render(vertices=3)
        rgba = self.image.read(components=4)
        ids = np.frombuffer(self.front.color_attachments[1].read(), dtype="f4").reshape(
            h, w
        )
        return rgba, ids

    def close(self):
        for vao, instances, buf in self.items.values():
            vao.release()
            instances.release()
            buf.release()
        for resource in (
            *self.targets,
            self.blank,
            self.quad,
            self.finish,
            self.program,
        ):
            resource.release()
        self.ctx.release()


class Software:
    """Rendu de secours sur le processeur, avec le rastériseur du MCP."""

    name = "Processeur"

    def close(self):
        pass

    def draw(self, frame, transparent):
        rasterize = api().studio_render._rasterize
        w, h = frame.size
        origin = frame.pan + [w / 2, h / 2]
        depth = np.full((h, w), np.inf)
        ids = np.zeros((h, w), dtype=np.int32)
        rgb = np.full((h, w, 4), [235, 242, 246, 255], dtype=np.uint8)
        draws = []
        for key, batch in frame.batches.items():
            for data in batch:
                draws.append((np.dot(frame.axes[2], data[:3]), key, data))
        for _, key, data in sorted(draws, reverse=True):
            mesh = frame.scene.meshes[key]
            part = int(data[-1])
            view = (
                mesh.triangles @ frame.scene.rotation[part - 1].T + np.array(data[:3])
            ) @ frame.axes.T
            xy = view[:, :, :2] * frame.scale + origin
            x, y = np.maximum(0, np.floor(xy.min(axis=(0, 1))).astype(int))
            right, bottom = np.minimum((w, h), np.ceil(xy.max(axis=(0, 1))).astype(int))
            if right <= x or bottom <= y:
                continue
            window = np.s_[y:bottom, x:right]
            z = depth[window].copy()
            faces = rasterize(xy - [x, y], view[:, :, 2], z)
            hit = faces >= 0
            depth[window] = z
            ids[window][hit] = part
            indices = faces[hit]
            normal = np.cross(view[:, 1] - view[:, 0], view[:, 2] - view[:, 0])
            normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-8)
            normal[normal[:, 2] > 0] *= -1
            light = 0.58 + 0.5 * np.clip(normal @ [-0.38, -0.78, -0.51], 0, 1)
            base = mesh.colors[indices, :3] if data[5] < 0 else np.array(data[5:8])
            alpha = mesh.colors[indices, 3:4] * (0.43 if transparent else 1.0)
            pixels = rgb[window][:, :, :3]
            pixels[hit] = np.clip(
                (base * light[indices, None] * 255 + 5) * alpha
                + pixels[hit] * (1 - alpha),
                0,
                255,
            )
        outline = np.zeros_like(ids, dtype=bool)
        outline[1:] |= ids[1:] != ids[:-1]
        outline[:, 1:] |= ids[:, 1:] != ids[:, :-1]
        rgb[outline, :3] = rgb[outline, :3] * 0.54 + 16
        return rgb.tobytes(), ids
