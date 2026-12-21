"""State-owner policy for semantic face targets and persistent face learning."""
from .faces import face_score, people_in_view, rank_face
from .speakers import cosine


def public_face(row):
    return {key:value for key,value in row.items() if not key.startswith('_')}


def target_allowed(face, faces, subject, attribution, pending, recent_competitor=False,
                   introduction_source=False, settled_view=False):
    # Who is in the room: a flicker or a tiny far face (a picture on the wall) is nobody.
    faces = people_in_view(faces)
    only = len(faces)==1 and faces[0]['track_id']==face['track_id']
    if subject == 'self':
        # A short, clean introduction can identify the sole visible face without
        # supplying enough audio to train a voice profile. Passive learning keeps
        # its existing acoustic eligibility gate.
        source_allowed = attribution.learning_eligible or (
            introduction_source and attribution.track_id is not None and
            attribution.reason in {'session_track', 'acoustic_match', 'self_introduction'})
        return bool(face.get('sole_face_throughout') and only and
            (settled_view or face.get('box',[0,0,0,0])[2]*face.get('box',[0,0,0,0])[3]>=.025) and
            source_allowed and not recent_competitor)
    # A targeted delivered question or a uniquely presented face permits an introducer to answer.
    if pending and pending.get('face_track_id')==face['track_id']: return True
    if only: return True
    presented = [f for f in faces if f.get('newly_presented')]
    if len(presented)==1 and presented[0]['track_id']==face['track_id']: return True
    unknown = [f for f in faces if not f.get('identity')]
    known_source = attribution.person_id and any(f.get('identity')==attribution.person_id for f in faces)
    return bool(known_source and len(unknown)==1 and unknown[0]['track_id']==face['track_id'])


# How much a face must look like a person's saved views before a view is added to them. Unasked, the
# recognizer's own bar. Named by a person ("this is Exudica", at her face), the floor only keeps out
# somebody else's face: in the logged runs up to December 1 a different person's face scored .12 at the
# median and .24 at the 99th percentile against the owner's or the guest's saved views, while the guest
# herself, in glasses and lamp light, scored .3 to .6 against the two views saved of her.
OWN_FLOOR = .55
NAMED_OWN_FLOOR = .35


def learning_samples(face, capture, person_id, store, own_floor=OWN_FLOOR):
    samples = [s for s in face.get('_samples',()) if s.eligible and s.vector is not None and
               s.session_id==capture.session_id and capture.started_at<=s.at<=capture.speech_ended_at]
    if len(samples)<2 or samples[-1].at-samples[0].at<.8: return (), 'need_clear_compatible_views'
    return vetted_samples(samples, person_id, store, own_floor)


def named_views(face, capture, person_id, store):
    """The views to save when a person names the face in view (owner, December 1: "if a person is in view
    and someone tells you their name it's saved the way an animal's is"). One view is enough, as one photo
    is for a pet: the best of what the camera has of this face, a clear view before a dim or soft one,
    and a second only when it plainly shows the same face. Nobody else's saved face may rival it."""
    views = [s for s in face.get('_samples',()) if s.vector is not None and (s.eligible or s.nameable)
             and s.aligned and s.original and s.session_id==capture.session_id]
    if not views: return (), 'need_clear_compatible_views'
    views.sort(key=lambda s:(s.eligible, s.detector_score*min(s.width,200.)), reverse=True)
    chosen = [views[0]]
    for other in views[1:]:
        if abs(other.at-views[0].at)>=.8 and cosine(other.vector,views[0].vector)>=.6:
            chosen.append(other)
            break
    return vetted_samples(sorted(chosen,key=lambda s:s.at), person_id, store, NAMED_OWN_FLOOR)


def stranger(face):
    """Nobody saved: not recognized, and not close to anyone's saved face either."""
    return not face.get('identity') and not face.get('resembles')


def clear_views(face):
    """The face's views clear enough to learn from. October 24 (1bfce8af): the owner's blurry
    face on a fresh track, or the guest turned away, was at times the only stranger in view."""
    return [s for s in face.get('_samples',()) if s.eligible and s.vector is not None]


def appearance(face):
    """The face's embedding for comparing later views: a clear view, else its track's or any view's."""
    clear = clear_views(face)
    return clear[0].vector if clear else face.get('_vector') or next(
        (s.vector for s in face.get('_samples',()) if s.vector is not None), None)


def vetted_samples(samples, person_id, store, own_floor=OWN_FLOOR):
    """Compatible views of one face that no other saved person rivals."""
    namespace = samples[0].namespace
    if any(s.namespace!=namespace for s in samples): return (), 'namespace_conflict'
    if any(cosine(a.vector,b.vector)<.6 for a in samples for b in samples): return (), 'incompatible_face_views'
    profiles = store.face_profiles(namespace)
    own = profiles.get(person_id)
    for sample in samples:
        ranked = rank_face(sample.vector, profiles)
        own_score = face_score(sample.vector,own) if own else None
        rivals = [(p,score) for p,score in ranked if p!=person_id]
        if rivals and rivals[0][1]>=.45 and (own_score is None or own_score-rivals[0][1]<.1):
            return (), 'competing_face_identity'
        if own and own_score<own_floor: return (), 'existing_face_profile_conflict'
    return tuple(samples), 'eligible'
