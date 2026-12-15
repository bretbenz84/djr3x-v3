"""Triangle ranges of complete, disconnected parts in the bundled geometry.npz.

The export batches by material. These half-open spans come from labelling connected
components by shared XYZ, then identifying the links, pins and jaws by their bounds.
Keep the original vertices, UV projection and material. Unlisted faces stay on their
original parent. Only split once, when constructing the view.
"""

PARTS = {
    0: {
        'throttle_cuff': [[23566, 24166]],
    },
    1: {
        # Only the hanging link and its collars move. The cheeks and box
        # around the axle (60510:62736) remain on the fixed chassis.
        'throttle_upper': [[46004, 48680]],
        'throttle_lower': [[49350, 50550], [51150, 56550]],
        'throttle_bend': [[48680, 49350], [50550, 51150]],
        'throttle_cuff': [[56550, 58566]],
        'throttle_front': [[58566, 59166], [59766, 59842]],
        'throttle_back': [[59166, 59766], [59842, 59910]],
    },
    6: {
        'throttle_lower': [[0, 24]],
    },
    121: {
        'throttle_cuff': [[11520, 15360]],
    },
    123: {
        'throttle_cuff': [[0, 384]],
    },
    11: {
        'hero_pair': [[0, 3996]],
        'hero_thumb': [[3996, 4664]],
    },
    3: {
        'poker_bend': [[2657, 3257]],
    },
    4: {
        'poker_upper': [[3912, 5616]],
        'poker_bend': [[11126, 12998]],
        'poker_cuff': [[5616, 6816], [10526, 11126]],
    },
    120: {
        'poker_upper': [[30908, 33596]],
        'poker_bend': [[24576, 26880], [27644, 28220], [29564, 30908]],
        'poker_rod': [[26880, 27644]],
    },
    122: {
        'poker_upper': [[9600, 11136]],
        'poker_bend': [[5376, 6144], [6720, 7296], [8832, 9600], [11324, 11512]],
        'poker_rod': [[7296, 8064]],
    },
    131: {
        'poker_upper': [[4728, 7880]],
        'poker_bend': [[3152, 4728]],
        'poker_ram': [[0, 1576]],
    },
    132: {
        'poker_wire': [[0, 80]],
    },
}


def articulated_batches(batches, geometry):
    import numpy as np
    for batch in batches:
        vertices = geometry[batch['id']]
        groups = PARTS.get(int(batch['id'].removeprefix('mesh_')))
        if not groups:
            yield batch, vertices
            continue
        triangles = vertices.reshape(-1, 3, 6)
        remaining = np.ones(len(triangles), dtype=bool)
        for group, spans in groups.items():
            pieces = []
            for start, end in spans:
                remaining[start:end] = False
                pieces.append(triangles[start:end])
            yield dict(batch, group=group), np.concatenate(pieces).reshape(-1, 6)
        if remaining.any():
            yield batch, triangles[remaining].reshape(-1, 6)
