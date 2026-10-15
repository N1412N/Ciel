# CIEL 3D MODEL STUDIO ENGINE
import os, time, math, base64
import numpy as np
import trimesh

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), 'static', 'generated', '3d')
os.makedirs(OUTPUT_DIR, exist_ok=True)

def extrude_fan(pts, height):
    n = len(pts)
    h2 = height * 0.5
    top_verts = [[x, y, h2] for x, y in pts]
    bot_verts = [[x, y, -h2] for x, y in pts]
    top_center = [0.0, 0.0, h2]
    bot_center = [0.0, 0.0, -h2]
    verts = [top_center, bot_center] + top_verts + bot_verts
    faces = []
    for i in range(n):
        ni = (i + 1) % n
        faces.append([0, 2 + i, 2 + ni])
        faces.append([1, 2 + n + ni, 2 + n + i])
        t1, t2 = 2 + i, 2 + ni
        b1, b2 = 2 + n + i, 2 + n + ni
        faces.append([t1, b1, t2])
        faces.append([t2, b1, b2])
    m = trimesh.Trimesh(vertices=np.array(verts), faces=np.array(faces))
    m.fix_normals()
    return m

def create_mana_crystal(facets=6, height=2.4, radius=0.7, noise_scale=0.03):
    vertices = [[0.0, height * 0.5, 0.0]]
    for i in range(facets):
        angle = 2.0 * math.pi * i / facets
        r = radius * (1.0 + np.random.uniform(-noise_scale, noise_scale))
        vertices.append([r * math.cos(angle), height * 0.25, r * math.sin(angle)])
    for i in range(facets):
        angle = 2.0 * math.pi * i / facets + (math.pi / facets) * 0.2
        r = radius * 0.9 * (1.0 + np.random.uniform(-noise_scale, noise_scale))
        vertices.append([r * math.cos(angle), -height * 0.25, r * math.sin(angle)])
    vertices.append([0.0, -height * 0.5, 0.0])
    faces = []
    for i in range(facets):
        next_i = (i + 1) % facets
        faces.append([0, 1 + i, 1 + next_i])
    for i in range(facets):
        next_i = (i + 1) % facets
        u1, u2 = 1 + i, 1 + next_i
        l1, l2 = 1 + facets + i, 1 + facets + next_i
        faces.append([u1, l1, u2])
        faces.append([u2, l1, l2])
    bot_idx = 1 + 2 * facets
    for i in range(facets):
        next_i = (i + 1) % facets
        l1, l2 = 1 + facets + i, 1 + facets + next_i
        faces.append([bot_idx, l2, l1])
    mesh = trimesh.Trimesh(vertices=np.array(vertices), faces=np.array(faces))
    mesh.fix_normals()
    return mesh

def create_cyber_blade(length=2.5, width=0.35, thickness=0.08):
    blade = trimesh.creation.cone(radius=width*0.5, height=length*0.7, sections=4)
    blade.apply_scale([0.2, 1.0, 1.0])
    blade.apply_translation([0, length*0.25, 0])
    guard = trimesh.creation.box(extents=[width * 2.2, thickness * 1.5, width * 0.8])
    grip = trimesh.creation.cylinder(radius=thickness * 0.8, height=length * 0.3, sections=12)
    grip.apply_translation([0, -length * 0.15, 0])
    pommel = trimesh.creation.icosphere(subdivisions=2, radius=thickness * 1.2)
    pommel.apply_translation([0, -length * 0.3, 0])
    mesh = trimesh.util.concatenate([blade, guard, grip, pommel])
    mesh.fix_normals()
    return mesh

def create_aegis_shield(radius=1.0, depth=0.25, segments=16):
    u = np.linspace(0, math.pi * 2, segments, endpoint=False)
    verts = [[0, 0, depth * 1.4]]
    for angle in u:
        verts.append([radius * math.cos(angle), radius * 1.3 * math.sin(angle), depth * math.cos(angle * 0.5)])
    verts.append([0, 0, -depth * 0.2])
    for angle in u:
        verts.append([radius * 0.95 * math.cos(angle), radius * 1.25 * math.sin(angle), -depth * 0.2])
    mesh = trimesh.convex.convex_hull(np.array(verts))
    emblem = trimesh.creation.icosphere(subdivisions=2, radius=radius * 0.22)
    emblem.apply_translation([0, 0, depth * 1.2])
    combined = trimesh.util.concatenate([mesh, emblem])
    combined.fix_normals()
    return combined

def create_spur_gear(teeth=12, outer_radius=1.2, thickness=0.3):
    pts = []
    total_pts = teeth * 4
    for i in range(total_pts):
        angle = 2.0 * math.pi * i / total_pts
        r = outer_radius if (i % 4 in [0, 1]) else (outer_radius * 0.82)
        pts.append([r * math.cos(angle), r * math.sin(angle)])
    gear_body = extrude_fan(pts, thickness)
    hub = trimesh.creation.cylinder(radius=outer_radius * 0.45, height=thickness * 1.3, sections=24)
    mesh = trimesh.util.concatenate([gear_body, hub])
    mesh.fix_normals()
    return mesh

def create_hyperbolic_torus(major_r=1.2, minor_r=0.45, twists=3):
    u = np.linspace(0, 2 * math.pi, 48)
    v = np.linspace(0, 2 * math.pi, 20)
    U, V = np.meshgrid(u, v)
    twist_angle = twists * U
    X = (major_r + minor_r * np.cos(V + twist_angle)) * np.cos(U)
    Y = (major_r + minor_r * np.cos(V + twist_angle)) * np.sin(U)
    Z = minor_r * np.sin(V + twist_angle) * 1.2
    vertices = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    faces = []
    rows, cols = u.size, v.size
    for i in range(cols - 1):
        for j in range(rows - 1):
            p1 = i * rows + j
            p2 = i * rows + (j + 1)
            p3 = (i + 1) * rows + j
            p4 = (i + 1) * rows + (j + 1)
            faces.append([p1, p2, p3])
            faces.append([p2, p4, p3])
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces)
    mesh.fix_normals()
    return mesh

def create_sci_fi_drone(radius=0.9):
    core = trimesh.creation.icosphere(subdivisions=3, radius=radius)
    ring = trimesh.creation.torus(major_radius=radius * 1.25, minor_radius=radius * 0.08)
    eye = trimesh.creation.cylinder(radius=radius * 0.35, height=radius * 0.4, sections=24)
    rot = trimesh.transformations.rotation_matrix(math.pi * 0.5, [1, 0, 0])
    eye.apply_transform(rot)
    eye.apply_translation([0, radius * 0.8, 0])
    mesh = trimesh.util.concatenate([core, ring, eye])
    mesh.fix_normals()
    return mesh

def create_octagram_star_mesh(radius=1.2, height=0.35):
    pts = []
    for i in range(16):
        a = 2.0 * math.pi * i / 16 - math.pi * 0.5
        r = radius if (i % 2 == 0) else (radius * 0.414)
        pts.append([r * math.cos(a), r * math.sin(a)])
    star_body = extrude_fan(pts, height)
    gem = trimesh.creation.icosphere(subdivisions=2, radius=radius * 0.28)
    gem.apply_scale([1.0, 1.0, 1.5])
    combined = trimesh.util.concatenate([star_body, gem])
    combined.fix_normals()
    return combined

def create_terrain_landscape(size=2.5, res=35, height_scale=0.45):
    x = np.linspace(-size * 0.5, size * 0.5, res)
    y = np.linspace(-size * 0.5, size * 0.5, res)
    X, Y = np.meshgrid(x, y)
    Z = (np.sin(X * 2.5) * np.cos(Y * 2.5) * 0.5 + np.sin(X * 5.0 + Y * 3.0) * 0.25 + np.cos(np.sqrt(X**2 + Y**2) * 4.0) * 0.3) * height_scale
    verts = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    faces = []
    for i in range(res - 1):
        for j in range(res - 1):
            p1 = i * res + j
            p2 = i * res + (j + 1)
            p3 = (i + 1) * res + j
            p4 = (i + 1) * res + (j + 1)
            faces.append([p1, p3, p2])
            faces.append([p2, p3, p4])
    mesh = trimesh.Trimesh(vertices=verts, faces=faces)
    mesh.fix_normals()
    return mesh

def create_image_relief(image_path_or_b64, size=2.0, res=64, depth=0.35):
    from PIL import Image
    import io
    if image_path_or_b64.startswith('data:image'):
        b64_data = image_path_or_b64.split(',', 1)[1]
        img = Image.open(io.BytesIO(base64.b64decode(b64_data)))
    elif os.path.exists(image_path_or_b64):
        img = Image.open(image_path_or_b64)
    else:
        return create_terrain_landscape(size=size, res=res, height_scale=depth)
    img = img.convert('L').resize((res, res), Image.Resampling.BILINEAR)
    data = np.array(img, dtype=np.float32) / 255.0
    x = np.linspace(-size * 0.5, size * 0.5, res)
    y = np.linspace(-size * 0.5, size * 0.5, res)
    X, Y = np.meshgrid(x, y)
    Z = data * depth
    verts = np.column_stack([X.ravel(), -Y.ravel(), Z.ravel()])
    faces = []
    for i in range(res - 1):
        for j in range(res - 1):
            p1 = i * res + j
            p2 = i * res + (j + 1)
            p3 = (i + 1) * res + j
            p4 = (i + 1) * res + (j + 1)
            faces.append([p1, p3, p2])
            faces.append([p2, p3, p4])
    mesh = trimesh.Trimesh(vertices=verts, faces=faces)
    mesh.fix_normals()
    return mesh

def generate_3d_model(preset='crystal', prompt='', params=None, image_input=None):
    params = params or {}
    t0 = time.time()
    preset_lower = (preset or '').lower().strip()
    prompt_lower = (prompt or '').lower().strip()
    if preset_lower in ['auto', 'custom', 'prompt', '']:
        if any(w in prompt_lower for w in ['sword', 'blade', 'weapon', 'katana']): preset_lower = 'sword'
        elif any(w in prompt_lower for w in ['shield', 'aegis', 'armor']): preset_lower = 'shield'
        elif any(w in prompt_lower for w in ['gear', 'cogs', 'engine', 'robot']): preset_lower = 'gear'
        elif any(w in prompt_lower for w in ['star', 'octagram', 'tensura']): preset_lower = 'octagram'
        elif any(w in prompt_lower for w in ['torus', 'donut', 'mobius', 'ring']): preset_lower = 'torus'
        elif any(w in prompt_lower for w in ['drone', 'orb', 'sphere', 'scout']): preset_lower = 'drone'
        elif any(w in prompt_lower for w in ['terrain', 'landscape', 'mountain', 'wave']): preset_lower = 'terrain'
        elif image_input: preset_lower = 'relief'
        else: preset_lower = 'crystal'
    scale = float(params.get('scale', 1.0))
    if preset_lower == 'sword':
        mesh = create_cyber_blade(length=2.5 * scale, width=float(params.get('width', 0.35)), thickness=float(params.get('thickness', 0.08)))
        display_name = 'Cybernetic Mana Blade'
    elif preset_lower == 'shield':
        mesh = create_aegis_shield(radius=1.0 * scale, depth=float(params.get('depth', 0.25)))
        display_name = 'Aegis Runic Guardian Shield'
    elif preset_lower == 'gear':
        teeth = int(params.get('teeth', 12))
        mesh = create_spur_gear(teeth=teeth, outer_radius=1.2 * scale, thickness=float(params.get('thickness', 0.3)))
        display_name = f'Involute Precision Gear ({teeth}T)'
    elif preset_lower == 'octagram':
        mesh = create_octagram_star_mesh(radius=1.2 * scale, height=float(params.get('height', 0.35)))
        display_name = 'Tensura Great Sage Octagram'
    elif preset_lower == 'torus':
        mesh = create_hyperbolic_torus(major_r=1.2 * scale, minor_r=float(params.get('minor_r', 0.45)), twists=int(params.get('twists', 3)))
        display_name = 'Hyperbolic Sacred Mobius Torus'
    elif preset_lower == 'drone':
        mesh = create_sci_fi_drone(radius=0.9 * scale)
        display_name = 'Autonomous Scout Orb Drone'
    elif preset_lower == 'terrain':
        mesh = create_terrain_landscape(size=2.5 * scale, res=int(params.get('resolution', 35)), height_scale=float(params.get('depth', 0.45)))
        display_name = 'Topological Heightfield Matrix'
    elif preset_lower == 'relief' and image_input:
        mesh = create_image_relief(image_input, size=2.0 * scale, res=int(params.get('resolution', 64)), depth=float(params.get('depth', 0.35)))
        display_name = '3D Image Relief Bas-Relief Plaque'
    else:
        mesh = create_mana_crystal(facets=int(params.get('facets', 6)), height=2.4 * scale, radius=float(params.get('radius', 0.7)))
        display_name = 'Tensura Resonant Mana Crystal'
    mesh.apply_translation(-mesh.centroid)
    timestamp = int(time.time() * 1000)
    file_id = f'ciel_3d_{preset_lower}_{timestamp}'
    obj_filename = f'{file_id}.obj'
    stl_filename = f'{file_id}.stl'
    glb_filename = f'{file_id}.glb'
    obj_path = os.path.join(OUTPUT_DIR, obj_filename)
    stl_path = os.path.join(OUTPUT_DIR, stl_filename)
    glb_path = os.path.join(OUTPUT_DIR, glb_filename)
    mesh.export(obj_path, file_type='obj')
    mesh.export(stl_path, file_type='stl')
    try:
        mesh.export(glb_path, file_type='glb')
        has_glb = True
    except Exception:
        has_glb = False
    duration = round((time.time() - t0) * 1000, 1)
    bounds = mesh.bounding_box.extents.tolist() if hasattr(mesh, 'bounding_box') else [1.0, 1.0, 1.0]
    return {
        'status': 'success',
        'name': display_name,
        'preset': preset_lower,
        'vertices_count': len(mesh.vertices),
        'faces_count': len(mesh.faces),
        'bounds': [round(b, 2) for b in bounds],
        'duration_ms': duration,
        'obj_url': f'/static/generated/3d/{obj_filename}',
        'stl_url': f'/static/generated/3d/{stl_filename}',
        'glb_url': f'/static/generated/3d/{glb_filename}' if has_glb else None,
        'file_id': file_id
    }
