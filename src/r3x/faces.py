"""Bounded visual evidence. Face recognition never votes on acoustic identity."""
from collections import deque
from dataclasses import dataclass, field, replace
from uuid import uuid4
from .speakers import cosine


# Presence only: a 2 Hz analysis pass can publish ~0.6 s after capture.
# Keep one update interval of headroom; acoustic attribution uses its own windows.
VISIBLE_FACE_MAX_AGE = 1.5
# December 1 (3f8b9c8c): the Mac ran hot ten minutes in and a camera look took 2 to 8 seconds, not half a
# second. Every freshness window here assumed two looks a second, so each look began a new face, "no face
# in view" reached every reply and a guest sitting in front of him could not be named. A face now stays
# fresh for two and a half looks at the pace the camera is really keeping, never past SLOW_FACE_MAX_AGE.
SLOW_FACE_MAX_AGE = 8.
# Saved views of one person's face (memory.save_faces).
FACE_VIEWS_PER_PERSON = 12


def fresh(row, now):
    """Seen recently enough to count as in view, at the pace the camera was keeping when it was seen."""
    return 0 <= now-row['at'] <= row.get('fresh_for', VISIBLE_FACE_MAX_AGE)
# Narrower than this, a face is not someone in the room (present.saw_faces, October 17).
PERSON_MIN_PX = 48


def followed(row):
    """Followed past its first frame: a person, not a flicker (October 25, a0afcf85). A row
    without track timing (scripted callers) counts."""
    return row.get('track_first_seen') is None or row.get('at') is None or row['at'] > row['track_first_seen']


def counts_as_person(row):
    """A face that is someone in the room: followed and at least PERSON_MIN_PX wide.

    November 10 (968a2b65): a 21 px face in a picture on the wall, never embedded and a new
    track every frame, sat beside the owner in 354 of 360 frames. Counted as a second person,
    it refused the face of his self-introduction as ambiguous. Presence already ignored it."""
    return followed(row) and (row.get('face_width_px') or PERSON_MIN_PX) >= PERSON_MIN_PX


def people_in_view(faces):
    return [f for f in faces or () if counts_as_person(f)]


@dataclass(frozen=True)
class FaceSample:
    vector: tuple[float, ...] | None
    aligned: bytes
    original: bytes
    frame_id: str
    camera_id: str
    session_id: str
    at: float
    width: float
    detector_score: float
    sharpness: float
    brightness: float
    transform: tuple[float, ...]
    namespace: str
    eligible: bool
    native_box: tuple[float,...] = ()
    source_dimensions: tuple[int,int] = (0,0)
    source_frame_sha256: str = ""
    # Clear enough to save when a person names this face, though not to learn from unasked.
    nameable: bool = False


def iou(a,b):
    x,y = max(a[0],b[0]),max(a[1],b[1])
    width = max(0.,min(a[0]+a[2],b[0]+b[2])-x)
    height = max(0.,min(a[1]+a[3],b[1]+b[3])-y)
    intersect = width*height
    return intersect/max(1e-12,a[2]*a[3]+b[2]*b[3]-intersect)


def face_score(vector, refs):
    """How much a view looks like one person's saved views: the mean of its three closest. A person saved
    with and without glasses, in lamp light and daylight, is not marked down for the views that differ."""
    closest = sorted((cosine(vector,v) for v in refs), reverse=True)[:3]
    return sum(closest)/len(closest)


def rank_face(vector, profiles):
    if vector is None: return []
    return sorted(((person, face_score(vector,refs))
                   for person,refs in profiles.items() if refs), key=lambda p:p[1], reverse=True)


@dataclass
class FaceTrack:
    track_id: str
    box: tuple[float,float,float,float]
    last_seen: float
    vector: tuple[float,...] | None = None
    samples: deque = field(default_factory=lambda:deque(maxlen=3))
    identity: str | None = None
    strong_at: float = float('-inf')
    candidate: str | None = None
    candidate_since: float = 0.
    first_seen: float | None = None
    resembles: str | None = None   # Whoever this track looked most like at CONTINUITY or more.
    resembles_score: float = 0.
    named_view_at: float = float('-inf')


class FaceTracker:
    # Provisional EdgeFace operating points; requires robot-camera calibration.
    ACCEPT = .55
    MARGIN = .10
    CONTINUITY = .45

    def __init__(self, expressions=None):
        self.tracks = {}
        self.history = deque(maxlen=64)
        self.sample_history = deque()
        self.sample_bytes = 0
        self.epoch = 0
        self.last_at = float('-inf')
        self.interval = 0.   # Seconds between the last two looks.
        self.fresh_for = VISIBLE_FACE_MAX_AGE   # How long a face stays in view at the camera's present pace.
        self.expressions = expressions   # expressions.ExpressionWatch: what faces show, kept apart from who they are.

    def clear(self):
        self.epoch += 1
        if self.expressions is not None:
            self.expressions.clear()
        self.tracks.clear()
        self.history.clear()
        self.sample_history.clear()
        self.sample_bytes = 0

    def update(self, boxes, at, samples=None, profiles=None, readings=None):
        """readings: one blendshape dict or None per box, when the expression reader is on."""
        if at <= self.last_at: return ()
        if self.last_at != float('-inf'):
            # Two slow looks in a row are a slow camera; one long gap is a pause, and the face may be gone.
            pace, self.interval = min(at-self.last_at, self.interval), at-self.last_at
            self.fresh_for = min(SLOW_FACE_MAX_AGE, max(VISIBLE_FACE_MAX_AGE, 2.5*pace))
        fresh_for = self.fresh_for
        self.last_at = at
        while self.sample_history and at-self.sample_history[0][1].at>32:
            self.sample_bytes -= self.sample_history.popleft()[2]
        profiles = profiles or {}
        self.tracks = {k:t for k,t in self.tracks.items() if 0 <= at-t.last_seen < fresh_for}
        available = set(self.tracks)
        seen = []
        for index,box in enumerate(boxes[:12]):
            sample = samples[index] if samples is not None else None
            vector = sample.vector if sample else None
            scores = []
            for key in available:
                track = self.tracks[key]
                spatial = iou(box,track.box)
                compatible = vector is not None and track.vector is not None and cosine(vector,track.vector)>=self.CONTINUITY
                # With embeddings, position alone must never transfer identity.
                if spatial>.15 and (compatible or samples is None):
                    scores.append((spatial,key))
            scores.sort(reverse=True)
            key = scores[0][1] if scores and (len(scores)==1 or scores[0][0]-scores[1][0]>.1) else 'face-'+uuid4().hex
            available.discard(key)
            track = self.tracks.get(key) or FaceTrack(key,tuple(box),at)
            if track.first_seen is None:track.first_seen=at
            track.box,track.last_seen = tuple(box),at
            if vector is not None and (sample.eligible or track.vector is None): track.vector = vector
            keep = False
            if sample and sample.eligible and (not track.samples or at-track.samples[-1].at>=.8):
                if all(cosine(vector,s.vector)>=.6 for s in track.samples):
                    track.samples.append(replace(sample,aligned=b'',original=b''))
                    keep = True
            elif sample and sample.nameable and not sample.eligible and at-track.named_view_at>=.8:
                track.named_view_at = at   # Kept beside the clear views, for a person naming this face.
                keep = True
            if keep:
                size = len(sample.aligned)+len(sample.original)+20000
                self.sample_history.append((key,sample,size))
                self.sample_bytes += size
                while self.sample_history and (self.sample_bytes>16*1024*1024 or len(self.sample_history)>192 or at-self.sample_history[0][1].at>32):
                    self.sample_bytes -= self.sample_history.popleft()[2]
            ranked = rank_face(vector,profiles)
            score = ranked[0][1] if ranked else None
            if ranked and score>=self.CONTINUITY and score>track.resembles_score:
                track.resembles,track.resembles_score = ranked[0][0],score
            if track.resembles not in profiles: track.resembles,track.resembles_score = None,0.
            margin = score-ranked[1][1] if len(ranked)>1 else (score+1 if ranked else None)
            candidate = ranked[0][0] if ranked and score>=self.ACCEPT and margin>=self.MARGIN else None
            if track.identity not in profiles: track.identity = None
            if candidate:
                if track.identity and candidate!=track.identity:
                    track.identity = None  # Conflict removes a name immediately; no sticky wrong name.
                if track.candidate!=candidate:
                    track.candidate,track.candidate_since = candidate,at
                elif at-track.candidate_since>=.8:
                    track.identity,track.strong_at = candidate,at
            else:
                track.candidate = None
                # Recency is bounded and only survives compatible evidence on this track.
                if at-track.strong_at>max(2.,fresh_for) or (ranked and track.identity and
                    dict(ranked).get(track.identity,-1)<.4): track.identity = None
            self.tracks[key] = track
            center = box[0]+box[2]/2
            look = {}
            if self.expressions is not None and readings is not None:
                look = self.expressions.observe(box,track.identity,readings[index],at)
            seen.append({**look,'track_id':key,'face_epoch':self.epoch,'box':list(box),'at':at,'fresh_for':fresh_for,'track_first_seen':track.first_seen,
                'position':'left' if center<.33 else 'right' if center>.67 else 'center',
                'identity':track.identity,'evidence':'face_match' if track.identity else 'face_unresolved',
                # Too weak to name, close enough on this track that it is not a stranger's face.
                # October 20 (515d71db): Bret's blurry face (.77, then .41, never named) was
                # taken for the newcomer's.
                'resembles':track.resembles,
                'similarity':score,'margin':margin,'face_width_px':sample.width if sample else None,
                'detector_score':sample.detector_score if sample else None,
                'sharpness':sample.sharpness if sample else None,
                'brightness':sample.brightness if sample else None,
                'embedding_available':vector is not None,
                'learning_quality':bool(sample and sample.eligible),
                'nameable':bool(sample and (sample.eligible or sample.nameable)),
                'needs_closer_look':bool(sample and sample.width<96)})
        # Keep only tracks observed now or briefly absent. A finite crowd cannot accumulate hidden crops.
        self.tracks = dict(sorted(self.tracks.items(),key=lambda item:item[1].last_seen,reverse=True)[:12])
        self.history.append((at,tuple(seen)))
        return tuple(seen)

    def during(self, start, end):
        late = max(1., self.fresh_for-.5)   # One second at two looks a second; longer when looks are slow.
        start -= late-1.   # Slow looks: the one just before they spoke still shows who was there.
        frames = [(at,rows) for at,rows in self.history if start<=at<=end]
        if not frames or end-frames[-1][0]>late: return ()
        result = {}
        all_tracks = set()
        for at,rows in frames:
            all_tracks.update(r['track_id'] for r in rows if counts_as_person(r))
            for row in rows:
                result[row['track_id']] = {**row,'first_seen_in_capture':result.get(row['track_id'],{}).get('first_seen_in_capture',at)}
        answer = []
        latest_tracks={r['track_id'] for r in frames[-1][1]}
        crop_targets = {r['track_id'] for r in sorted(result.values(),key=lambda r:r['box'][2]*r['box'][3],reverse=True)[:3]}
        for row in result.values():
            if row['track_id'] not in latest_tracks:continue
            if end-row['at']>late: continue
            views = [s for key,s,_ in self.sample_history if key==row['track_id'] and start<=s.at<=end] if row['track_id'] in crop_targets else []
            evidence = tuple(sorted([s for s in views if s.eligible][-3:]+[s for s in views if not s.eligible][-2:], key=lambda s:s.at))
            track = self.tracks.get(row['track_id'])
            answer.append({**row,'sole_face_throughout':len(all_tracks)==1,
                'newly_presented':row.get('track_first_seen',float('-inf'))>start+.5,
                '_samples':evidence,
                '_vector':track.vector if track else None})   # Appearance, also from a blurry view.
        return tuple(answer)
