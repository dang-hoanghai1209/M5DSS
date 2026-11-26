"""Release packaging is distinct from the unchanged policy/allocation math."""
RELEASE_VERSION='trajectory-1.1'
POLICY_VERSION='trajectory-1'
RESULT_SCHEMA_VERSION='trajectory-results-2'
ALLOCATION_VERSIONS={'Cân đối':'balanced-risk-1','Ưu tiên rủi ro':'risk-greedy-1','Lợi ích biên':'legacy-block-heap-v2','Phản thực tế':'counterfactual-block-1'}

def metadata(allocation,model_version='unspecified',calibration_version='none',policy_version=POLICY_VERSION):
    return dict(release_version=RELEASE_VERSION,policy_version=policy_version,
                allocation_version=ALLOCATION_VERSIONS.get(allocation,'external-or-unspecified'),
                model_version=model_version,calibration_version=calibration_version,
                result_schema_version=RESULT_SCHEMA_VERSION)
