#include "dcmtk/config/osconfig.h"

#include "scanstation.h"
#include "../outbox/resmgr/events.h"
#include "../tagger/proposal.h"

#include "dcmtk/dcmdata/dcdeftag.h"
#include "dcmtk/dcmdata/dcfilefo.h"
#include "dcmtk/dcmdata/dcuid.h"
#include "dcmtk/dcmdata/dcvrcs.h"
#include "dcmtk/dcmdata/dcvrlo.h"
#include "dcmtk/dcmdata/dcvrpn.h"
#include "dcmtk/dcmdata/libi2d/i2d.h"
#include "dcmtk/dcmdata/libi2d/i2dbmps.h"
#include "dcmtk/dcmdata/libi2d/i2dplsc.h"
#include "dcmtk/dcmnet/scu.h"

#include <algorithm>
#include <cerrno>
#include <charconv>
#include <cstdint>
#include <cstdlib>
#include <fcntl.h>
#include <iostream>
#include <stdexcept>
#include <string_view>
#include <system_error>
#include <tuple>
#include <unistd.h>
#include <utility>

namespace dicom {
namespace {
constexpr char device_path[] = "/dev/dicom/outbox";

void check(const OFCondition& condition, const char* action) {
    if (condition.bad()) {
        throw std::runtime_error(std::string(action) + ": " + condition.text());
    }
}

std::system_error io_error(const char* action) {
    return std::system_error(errno, std::generic_category(), action);
}

class DeviceFile {
public:
    explicit DeviceFile(int flags) : fd(open(device_path, flags)) {
        if (fd == -1) throw io_error("Open outbox");
    }
    ~DeviceFile() { close(fd); }
    DeviceFile(const DeviceFile&) = delete;
    DeviceFile& operator=(const DeviceFile&) = delete;

    const int fd;
};

std::string json_string(std::string_view value) {
    constexpr char hex[] = "0123456789abcdef";
    std::string quoted = "\"";
    for (unsigned char c : value) {
        if (c == '"' || c == '\\') quoted += '\\';
        if (c < 32) {
            quoted += "\\u00";
            quoted += hex[c >> 4];
            quoted += hex[c & 15];
        } else {
            quoted += static_cast<char>(c);
        }
    }
    return quoted + '"';
}

class CompletionChannel {
public:
    CompletionChannel() : channel_(ChannelCreate(_NTO_CHF_PRIVATE)) {
        if (channel_ == -1) throw io_error("Create completion channel");
        connection_ = ConnectAttach(0, 0, channel_, _NTO_SIDE_CHANNEL, _NTO_COF_CLOEXEC);
        if (connection_ == -1) {
            const auto error = io_error("Connect completion channel");
            ChannelDestroy(channel_);
            throw error;
        }
    }

    ~CompletionChannel() {
        if (registered_) MsgUnregisterEvent(&event_);
        ConnectDetach(connection_);
        ChannelDestroy(channel_);
    }

    CompletionChannel(const CompletionChannel&) = delete;
    CompletionChannel& operator=(const CompletionChannel&) = delete;

    int subscribe(int device_fd) {
        SIGEV_PULSE_INIT(&event_, connection_, SIGEV_PULSE_PRIO_INHERIT, device::completion_code, 0);
        event_.sigev_notify |= SIGEV_FLAG_SIVAL_INT;
        SIGEV_MAKE_UPDATEABLE(&event_);
        if (MsgRegisterEvent(&event_, device_fd) == -1) throw io_error("Register completion event");
        registered_ = true;
        device::CompletionRequest request{event_, 0};
        const int error = devctl(device_fd, device::register_completion, &request, sizeof(request), nullptr);
        if (error != EOK) throw std::system_error(error, std::generic_category(), "Subscribe to completion events");
        if (request.number <= 0) throw std::runtime_error("Outbox returned an invalid completion number");
        return request.number;
    }

    void wait(int number, const std::string& id, bool wait_for_retry) const {
        struct timespec clock{};
        if (clock_gettime(CLOCK_MONOTONIC, &clock) == -1) throw io_error("Read completion clock");
        const auto seconds = wait_for_retry ? 90 : 30;
        const std::uint64_t deadline = (static_cast<std::uint64_t>(clock.tv_sec) + seconds) * 1'000'000'000 +
                                       clock.tv_nsec;
        bool failed = false;
        for (;;) {
            if (TimerTimeout(CLOCK_MONOTONIC, TIMER_ABSTIME | _NTO_TIMEOUT_RECEIVE,
                             nullptr, &deadline, nullptr) == -1) throw io_error("Set completion wait");
            struct _pulse pulse{};
            if (MsgReceivePulse(channel_, &pulse, sizeof(pulse), nullptr) == -1) {
                if (errno == EINTR) continue;
                if (errno != ETIMEDOUT) throw io_error("Receive outbox completion");
                std::cout << (failed ? "Retry pending " : "Pending ") << id << std::endl;
                return;
            }
            if (pulse.code != device::completion_code) continue;
            const int value = pulse.value.sival_int;
            if (value != number && value != -number) continue;
            failed = value < 0;
            std::cout << id << (failed ? " failed" : " sent") << std::endl;
            if (!failed || !wait_for_retry) return;
        }
    }

private:
    int channel_;
    int connection_;
    struct sigevent event_{};
    bool registered_ = false;
};

void submit(const Submission& object, bool wait_for_retry) {
    const std::string record = "{\"id\":" + json_string(object.id) +
        ",\"file_path\":" + json_string(object.file_path) +
        ",\"tag_text\":" + json_string(object.tag_text) + "}\n";
    CompletionChannel completions;
    const DeviceFile device(O_WRONLY | O_CLOEXEC);
    const int number = completions.subscribe(device.fd);
    ssize_t written;
    do {
        written = write(device.fd, record.data(), record.size());
    } while (written == -1 && errno == EINTR);
    if (written == -1) throw io_error("Submit to outbox");
    if (static_cast<std::size_t>(written) != record.size()) {
        throw std::runtime_error("Outbox did not accept the whole record");
    }
    std::cout << "Submitted " << object.id << std::endl;
    completions.wait(number, object.id, wait_for_retry);
}

void print_status() {
    DeviceFile device(O_RDONLY);
    char buffer[4096];
    for (;;) {
        const ssize_t count = read(device.fd, buffer, sizeof(buffer));
        if (count == 0) return;
        if (count == -1 && errno == EINTR) continue;
        if (count == -1) throw io_error("Read outbox status");
        if (!std::cout.write(buffer, count)) throw std::runtime_error("Print outbox status");
    }
}

struct FindResponses {
    OFList<QRResponse*> items;
    ~FindResponses() {
        for (auto* response : items) delete response;
    }
};

std::string get_text(DcmItem& item, const DcmTagKey& key) {
    OFString value;
    item.findAndGetOFStringArray(key, value);
    return value.c_str();
}

bool printable(std::string_view value) {
    return std::all_of(value.begin(), value.end(), [](unsigned char c) { return c >= 32 && c <= 126; });
}

bool valid(const CaptureTags& tags) {
    return printable(tags.name) && printable(tags.description) && printable(tags.body_part) &&
           DcmPersonName::checkStringValue(tags.name.c_str(), "1").good() &&
           DcmLongString::checkStringValue(tags.description.c_str(), "1").good() &&
           DcmCodeString::checkStringValue(tags.body_part.c_str(), "1").good();
}

void save_picture(DcmFileFormat& file, E_TransferSyntax syntax, const std::string& output) {
    if (output.empty() || output.front() != '/') {
        throw std::invalid_argument("Use an absolute output path");
    }
    std::string pending = output + ".XXXXXX";
    const int fd = mkstemp(pending.data());
    if (fd == -1) throw io_error("Create picture file");
    close(fd);
    try {
        check(file.saveFile(pending.c_str(), syntax), "Save picture");
        if (link(pending.c_str(), output.c_str()) == -1) throw io_error("Set picture output path");
    } catch (...) {
        unlink(pending.c_str());
        throw;
    }
    unlink(pending.c_str());
}

class CaptureStation final : public ScanStation {
public:
    CaptureStation(const char* host, unsigned short port, const char* worklist_ae,
                   std::string output) : host_(host), port_(port), worklist_ae_(worklist_ae),
                                         output_(std::move(output)) {}

    std::vector<WorkOrder> query_worklist(const std::string& station_ae) override {
        DcmSCU scu;
        scu.setAETitle(station_ae.c_str());
        scu.setPeerHostName(host_);
        scu.setPeerPort(port_);
        scu.setPeerAETitle(worklist_ae_);
        scu.setConnectionTimeout(5);
        scu.setACSETimeout(5);
        scu.setDIMSEBlockingMode(DIMSE_NONBLOCKING);
        scu.setDIMSETimeout(10);
        const char* model = UID_FINDModalityWorklistInformationModel;
        check(scu.addPresentationContext(model, {UID_LittleEndianExplicitTransferSyntax,
                                                 UID_LittleEndianImplicitTransferSyntax}), "Set worklist model");

        DcmDataset query;
        for (const auto& key : {DCM_PatientID, DCM_AccessionNumber, DCM_StudyInstanceUID,
                                DCM_PatientName, DCM_RequestedProcedureDescription}) {
            check(query.putAndInsertString(key, ""), "Set worklist return key");
        }
        DcmItem* step = nullptr;
        check(query.findOrCreateSequenceItem(DCM_ScheduledProcedureStepSequence, step), "Set worklist step");
        check(step->putAndInsertString(DCM_ScheduledStationAETitle, station_ae.c_str()), "Set station filter");
        check(step->putAndInsertString(DCM_ScheduledProcedureStepID, ""), "Request step ID");

        check(scu.initNetwork(), "Open worklist connection");
        check(scu.negotiateAssociation(), "Connect to worklist");
        const auto context = scu.findPresentationContextID(model, "");
        if (!context) throw std::runtime_error("Worklist model was refused");
        FindResponses responses;
        check(scu.sendFINDRequest(context, &query, &responses.items), "Query worklist");
        check(scu.releaseAssociation(), "Close worklist connection");
        if (responses.items.empty() || responses.items.back()->m_status != STATUS_FIND_Success) {
            throw std::runtime_error("Worklist query did not complete");
        }

        std::vector<WorkOrder> orders;
        for (const auto* response : responses.items) {
            auto* data = response->m_dataset;
            if (!data) continue;
            DcmItem* scheduled = nullptr;
            check(data->findAndGetSequenceItem(DCM_ScheduledProcedureStepSequence, scheduled), "Read worklist step");
            WorkOrder order{get_text(*data, DCM_PatientID), get_text(*data, DCM_AccessionNumber),
                            get_text(*data, DCM_StudyInstanceUID), get_text(*scheduled, DCM_ScheduledProcedureStepID),
                            get_text(*data, DCM_PatientName), get_text(*data, DCM_RequestedProcedureDescription)};
            if (order.patient_id.empty() || order.accession_number.empty() || order.study_instance_uid.empty() ||
                order.scheduled_step_id.empty() || !printable(order.patient_id) ||
                !printable(order.accession_number) || !printable(order.scheduled_step_id)) {
                throw std::runtime_error("Worklist order has invalid identifiers");
            }
            orders.push_back(std::move(order));
        }
        std::sort(orders.begin(), orders.end(), [](const WorkOrder& a, const WorkOrder& b) {
            return std::tie(a.accession_number, a.scheduled_step_id, a.study_instance_uid) <
                   std::tie(b.accession_number, b.scheduled_step_id, b.study_instance_uid);
        });
        return orders;
    }

    std::optional<CaptureTags> confirm_tags(const WorkOrder& order, CaptureTags tags) override {
        const bool edit_body_part = !tags.body_part.empty();
        bool picture_proposal = edit_body_part;
        std::cout << "Selected " << order.accession_number << '\n';
        for (;;) {
            std::cout << "PatientName=" << (printable(tags.name) ? tags.name : "[edit required]")
                      << "\nStudyDescription=" << (printable(tags.description) ? tags.description : "[edit required]")
                      << '\n';
            if (edit_body_part) {
                std::cout << (picture_proposal ? "BodyPartExamined (picture)=" : "BodyPartExamined=")
                          << (printable(tags.body_part) ? tags.body_part : "[edit required]") << '\n';
            }
            std::cout << "Enter confirm, reject or cancel:\n";
            std::string action;
            if (!std::getline(std::cin, action) || action == "cancel") return std::nullopt;
            if (action == "confirm") {
                if (!valid(tags)) {
                    std::cout << "Invalid tag values. Reject and enter printable DICOM text.\n";
                    continue;
                }
                std::cout << "Confirmed tags\n";
                return tags;
            }
            if (action == "reject") {
                std::cout << "Proposal rejected\nEnter PatientName:\n";
                if (!std::getline(std::cin, tags.name)) return std::nullopt;
                std::cout << "Enter StudyDescription:\n";
                if (!std::getline(std::cin, tags.description)) return std::nullopt;
                if (edit_body_part) {
                    std::cout << "Enter BodyPartExamined or leave blank:\n";
                    if (!std::getline(std::cin, tags.body_part)) return std::nullopt;
                    picture_proposal = false;
                }
            }
        }
    }

    Submission wrap(const WorkOrder& order, const std::string& picture_path,
                    const CaptureTags& tags) override {
        if (!valid(tags)) throw std::invalid_argument("Invalid confirmed tags");
        I2DBmpSource picture;
        picture.setImageFile(picture_path.c_str());
        I2DOutputPlugSC secondary_capture;
        Image2Dcm converter;
        converter.setValidityChecking(OFTrue, OFTrue, OFTrue);
        secondary_capture.setValidityChecking(OFTrue, OFTrue, OFTrue);
        converter.setOverrideKeys({
            ("PatientID=" + order.patient_id).c_str(), ("AccessionNumber=" + order.accession_number).c_str(),
            ("StudyInstanceUID=" + order.study_instance_uid).c_str(), ("PatientName=" + tags.name).c_str(),
            ("StudyDescription=" + tags.description).c_str(), "Modality=OT",
        });
        DcmDataset* image = nullptr;
        E_TransferSyntax syntax = EXS_Unknown;
        check(converter.convertFirstFrame(&picture, &secondary_capture, 1, image, syntax), "Wrap picture");
        DcmFileFormat file(image, OFFalse);
        check(converter.adjustByteOrder(1), "Set picture byte order");
        DcmItem* request = nullptr;
        check(image->findOrCreateSequenceItem(DCM_RequestAttributesSequence, request), "Add request attributes");
        check(request->putAndInsertString(DCM_ScheduledProcedureStepID, order.scheduled_step_id.c_str()), "Set step ID");
        const std::string uid = get_text(*image, DCM_SOPInstanceUID);
        if (uid.empty()) throw std::runtime_error("Picture has no image ID");
        std::string tag_text = "{\"00100010\":" + json_string(tags.name) +
            ",\"00081030\":" + json_string(tags.description);
        if (!tags.body_part.empty()) {
            check(image->putAndInsertString(DCM_BodyPartExamined, tags.body_part.c_str()), "Set body part");
            tag_text += ",\"00180015\":" + json_string(tags.body_part);
        }
        save_picture(file, syntax, output_);
        return {uid, output_, tag_text + '}'};
    }

    Job hand_to_outbox(const Submission& object, Outbox& outbox) override {
        return outbox.enqueue(object);
    }

private:
    const char* host_;
    unsigned short port_;
    const char* worklist_ae_;
    std::string output_;
};

unsigned parse_number(std::string_view text) {
    if (text.empty()) return 0;
    unsigned value = 0;
    const auto end = text.data() + text.size();
    const auto parsed = std::from_chars(text.data(), end, value);
    return parsed.ec == std::errc{} && parsed.ptr == end ? value : 0;
}

std::optional<std::size_t> select_order(const std::vector<WorkOrder>& orders) {
    for (std::size_t index = 0; index < orders.size(); ++index) {
        const auto& order = orders[index];
        std::cout << index + 1 << ' ' << order.accession_number << ' ' << order.patient_id << ' '
                  << order.scheduled_step_id << '\n';
    }
    for (;;) {
        std::cout << "Enter order number or cancel:\n";
        std::string choice;
        if (!std::getline(std::cin, choice) || choice == "cancel") return std::nullopt;
        const auto selected = parse_number(choice);
        if (selected > 0 && selected <= orders.size()) return selected - 1;
        std::cout << "Choose a listed order.\n";
    }
}

void run_capture(ScanStation& station, const char* station_ae, const char* picture, bool wait_for_retry) {
    const auto orders = station.query_worklist(station_ae);
    if (orders.empty()) {
        std::cout << "No orders\n";
        return;
    }
    const auto selected = select_order(orders);
    if (selected) {
        const auto& order = orders[*selected];
        const char* port_text = std::getenv("SCANSTATION_TAGGER_PORT");
        const unsigned port = port_text ? parse_number(port_text) : 0;
        const auto body_part = port <= 65535 ? tagger::propose(picture, static_cast<unsigned short>(port)) : "";
        const auto confirmed = station.confirm_tags(order, {order.patient_name, order.procedure_description, body_part});
        if (confirmed) {
            const auto object = station.wrap(order, picture, *confirmed);
            submit(object, wait_for_retry);
            return;
        }
    }
    std::cout << "Cancelled\n";
}
}
}

int main(int argc, char** argv) {
    try {
        if (argc == 2 && std::string_view(argv[1]) == "status") {
            dicom::print_status();
            return 0;
        }
        const bool wait_for_retry = argc == 9 && std::string_view(argv[8]) == "--wait-for-retry";
        if ((argc == 8 || wait_for_retry) && std::string_view(argv[1]) == "capture") {
            const auto port = dicom::parse_number(argv[3]);
            if (port == 0 || port > 65535) throw std::invalid_argument("Invalid worklist port");
            dicom::CaptureStation station(argv[2], static_cast<unsigned short>(port), argv[5], argv[7]);
            dicom::run_capture(station, argv[4], argv[6], wait_for_retry);
            return 0;
        }
        std::cerr << "Usage: scanstation capture HOST PORT STATION_AE WORKLIST_AE PICTURE OUTPUT [--wait-for-retry]\n"
                     "       scanstation status\n";
        return 2;
    } catch (const std::exception& error) {
        std::cerr << "Capture station: " << error.what() << '\n';
        return 1;
    }
}
