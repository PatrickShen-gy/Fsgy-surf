"""Lofting, plate solids and mesh exports."""
from collections import Counter
import struct
import numpy as np
THICKNESS = 0.012

def validate(vertices, faces, *, min_area2=1e-10):
    if not np.isfinite(vertices).all():
        raise ValueError('网格存在非有限坐标。')
    # 边的两个顶点编号打包为一个整数，同一无向边必须恰好正反各出现一次。
    a = faces.ravel().astype(np.int64)
    b = np.roll(faces, -1, axis=1).ravel()
    key = np.minimum(a, b)*len(vertices)+np.maximum(a, b)
    order = np.argsort(key)
    edges = key[order]
    if len(edges)%2 or np.any(edges[::2] != edges[1::2]) or np.any(edges[1:-1:2] == edges[2::2]):
        raise ValueError('网格存在未封闭边或非流形边。')
    directions = (a < b)[order]
    if np.any(directions[::2] == directions[1::2]):
        raise ValueError('相邻面方向不一致。')
    normals = np.cross(vertices[faces[:, 1]]-vertices[faces[:, 0]], vertices[faces[:, 2]]-vertices[faces[:, 0]])
    if np.any(np.linalg.norm(normals, axis=1) < min_area2):
        raise ValueError('网格存在退化三角形。')
    return dict(vertices=len(vertices), triangles=len(faces), closed_edges=True,
                bounds_m=[vertices.min(axis=0).tolist(), vertices.max(axis=0).tolist()],
                signed_volume_m3=float(np.einsum('ij,ij->i', vertices[faces[:, 0]], np.cross(vertices[faces[:, 1]], vertices[faces[:, 2]])).sum()/6))


def closed_loft(rings, *, center_fan=False):
    """相同顶点数的闭合剖面放样，端面按剖面的边界边三角化。"""
    from shapely import constrained_delaunay_triangles
    from shapely.geometry import Polygon
    rings = [np.array(r, copy=True) for r in rings]
    yz = rings[0][:, 1:]
    area = np.sum(yz[:, 0]*np.roll(yz[:, 1], -1)-yz[:, 1]*np.roll(yz[:, 0], -1))
    if area < 0:
        rings = [r[::-1] for r in rings]
    vertices = np.vstack(rings)
    n = len(rings[0])
    faces = []
    if center_fan:
        # 非共面四边形采用双线性中心点，避免固定对角线造成左右舷偏心。
        mid = (np.asarray(rings[:-1]) + np.asarray(rings[1:])) / 2
        centers = (mid + np.roll(mid, -1, axis=1)) / 2
        vertices = np.vstack((vertices, centers.reshape(-1, 3)))
    for i in range(len(rings)-1):
        for j in range(n):
            a, b = i*n+j, i*n+(j+1)%n
            if center_fan:
                c = len(rings)*n + a
                faces.extend([(a,b,c), (b,b+n,c), (b+n,a+n,c), (a+n,a,c)])
            else:
                faces.extend([(a, b, b+n), (a, b+n, a+n)])
    for offset, reverse in [(0, True), ((len(rings)-1)*n, False)]:
        yz = vertices[offset:offset+n, 1:]
        indices = {tuple(p): offset+i for i, p in enumerate(yz)}
        for triangle in constrained_delaunay_triangles(Polygon(yz)).geoms:
            face = tuple(indices[p] for p in list(triangle.exterior.coords)[:3])
            if triangle.exterior.is_ccw == reverse:
                face = face[::-1]
            faces.append(face)
    faces = np.array(faces, dtype=int)
    volume = np.einsum('ij,ij->i', vertices[faces[:, 0]], np.cross(vertices[faces[:, 1]], vertices[faces[:, 2]])).sum()/6
    if volume < 0:
        faces = faces[:, ::-1]
    return vertices, faces


def face_geometry(vertices, faces):
    triangles = vertices[faces]
    cross = np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])
    lengths = np.linalg.norm(cross, axis=1)
    if np.any(lengths < 1e-12):
        raise ValueError('存在退化三角面。')
    return cross/lengths[:, None], lengths/2, triangles.mean(axis=1)


def volume_centroid(vertices, faces):
    # 平移参考点改善薄壳体积的数值相消。
    ref = (vertices.min(axis=0)+vertices.max(axis=0))/2
    tri = vertices[faces]-ref
    dv = np.einsum('ij,ij->i', tri[:, 0], np.cross(tri[:, 1], tri[:, 2]))/6
    volume = dv.sum()
    if volume <= 0:
        raise ValueError('有向体积非正。')
    center = (dv[:, None]*tri.sum(axis=1)/4).sum(axis=0)/volume+ref
    return float(volume), center


def offset_shell(vertices, faces):
    """沿离散切平面内移12 mm；转角通过相邻面法向方程求交。

    多个非共面三角面共顶点时用最小二乘求交，内壁网格是等厚板的
    几何近似；权威板厚由BDF的PSHELL及VTK逐面属性固定为12 mm。
    """
    normals, _, _ = face_geometry(vertices, faces)
    matrix = np.zeros((len(vertices), 3, 3))
    rhs = np.zeros((len(vertices), 3))
    nn = normals[:, :, None]*normals[:, None, :]
    for i in range(3):
        np.add.at(matrix, faces[:, i], nn)
        np.add.at(rhs, faces[:, i], normals*THICKNESS)
    displacement = np.einsum('ijk,ik->ij', np.linalg.pinv(matrix, rcond=1e-5), rhs)
    inner = vertices-displacement
    n_inner, _, _ = face_geometry(inner, faces)
    bad = np.einsum('ij,ij->i', normals, n_inner) <= 0
    if np.any(bad):
        locations = vertices[faces[bad]].mean(axis=1)
        raise ValueError(f'内移翻面{int(bad.sum())}片；位置范围{locations.min(0)}..{locations.max(0)}')
    gaps = np.einsum('fij,fj->fi', displacement[faces], normals)
    errors = gaps-THICKNESS
    edges = Counter((int(a), int(b)) for face in faces for a, b in zip(face, np.roll(face, -1)))
    boundary = [(a, b) for a, b in edges if (b, a) not in edges]
    n = len(vertices)
    rims = [(b, a, a+n) for a, b in boundary]+[(b, a+n, b+n) for a, b in boundary]
    solid_vertices = np.vstack([vertices, inner])
    solid_faces = np.vstack([faces, faces[:, ::-1]+n, np.array(rims, dtype=int)])
    check = validate(solid_vertices, solid_faces)
    check.update(boundary_edges_before_rim=len(boundary),
                 normal_gap_min_mm=float(gaps.min()*1000),
                 normal_gap_max_mm=float(gaps.max()*1000),
                 normal_gap_rms_error_mm=float(np.sqrt(np.mean(errors**2))*1000),
                 note=f'内壁为离散等距近似；PSHELL/VTK板厚属性严格为{THICKNESS*1000:g} mm。')
    return inner, solid_vertices, solid_faces, check


def write_obj(path, vertices, faces):
    with path.open('w', encoding='utf-8') as f:
        f.write('# units: m; indexed triangle mesh\n')
        for p in vertices:
            f.write('v %.9f %.9f %.9f\n' % tuple(p))
        for face in faces+1:
            f.write('f %d %d %d\n' % tuple(face))


def write_stl(path, vertices, faces, description=None):
    normals, _, _ = face_geometry(vertices, faces)
    dtype = np.dtype([('normal', '<f4', 3), ('points', '<f4', (3, 3)), ('attribute', '<u2')])
    data = np.zeros(len(faces), dtype=dtype)
    data['normal'], data['points'] = normals, vertices[faces]
    with path.open('wb') as f:
        title = description or f'Hollow ship shell; units m; nominal thickness {THICKNESS*1000:g} mm'
        f.write(title.encode('ascii')[:80].ljust(80, b'\0'))
        f.write(struct.pack('<I', len(faces)))
        f.write(data.tobytes())


def write_vtk(path, vertices, faces, thickness=None):
    with path.open('w', encoding='ascii') as f:
        f.write('# vtk DataFile Version 3.0\nShip mesh; units m\nASCII\nDATASET POLYDATA\n')
        f.write(f'POINTS {len(vertices)} double\n')
        np.savetxt(f, vertices, fmt='%.10f')
        f.write(f'POLYGONS {len(faces)} {len(faces)*4}\n')
        np.savetxt(f, np.column_stack([np.full(len(faces), 3), faces]), fmt='%d')
        if thickness is not None:
            f.write(f'CELL_DATA {len(faces)}\nSCALARS thickness_m double 1\nLOOKUP_TABLE default\n')
            np.savetxt(f, np.full(len(faces), thickness), fmt='%.6f')


def write_bdf(path, vertices, faces, density):
    with path.open('w', encoding='ascii') as f:
        f.write('$ SI units m, kg, s. Mesh/property bulk data only; no loads or constraints.\n')
        f.write(f'$ Open top; midsurface triangles; PSHELL thickness {THICKNESS} m.\nBEGIN BULK\n')
        f.write(f'MAT1,1,2.06E11,,0.3,{density:.6f}\nPSHELL,1,1,{THICKNESS:.9f},1,,1\n')
        for i, (x, y, z) in enumerate(vertices, 1):
            f.write(f"{'GRID*':8}{i:16d}{'':16}{x:16.9f}{y:16.9f}\n{'*':8}{z:16.9f}\n")
        for i, face in enumerate(faces+1, 1):
            f.write(f'CTRIA3,{i},1,{face[0]},{face[1]},{face[2]}\n')
        f.write('ENDDATA\n')
