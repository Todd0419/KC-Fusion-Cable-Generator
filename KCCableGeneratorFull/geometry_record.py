import copy
KEY="community_geometry_v1"
def copy_record(rec,previous=None):
    source={k:copy.deepcopy(rec[k]) for k in ('parts','cfg','ends','actual_total_mm','overview','leads','angles','lead_dimensions') if k in rec}
    return {"schema":1,"source":source}
