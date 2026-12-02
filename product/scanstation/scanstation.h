#pragma once
#include "../outbox/outbox.h"
#include <vector>

namespace dicom {
struct WorkOrder {
    std::string patient_id;
    std::string accession_number;
    std::string study_instance_uid;
    std::string scheduled_step_id;
    std::string patient_name;
    std::string procedure_description;
};

struct CaptureTags {
    std::string name;
    std::string description;
    std::string body_part;
};

class ScanStation {
public:
    virtual ~ScanStation() = default;
    virtual std::vector<WorkOrder> query_worklist(const std::string& station_ae) = 0;
    // No value means the operator cancelled. Only confirmed tags may be wrapped.
    virtual std::optional<CaptureTags> confirm_tags(const WorkOrder& order, CaptureTags tags) = 0;
    virtual Submission wrap(const WorkOrder& order, const std::string& picture_path,
                            const CaptureTags& tags) = 0;
    virtual Job hand_to_outbox(const Submission& object, Outbox& outbox) = 0;
};
}
