// A passive Media Foundation sensor observer. This helper never opens a video source.
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <wrl.h>
#include <atomic>
#include <memory>
#include <string>

using Microsoft::WRL::ComPtr;
using Microsoft::WRL::Make;
using Microsoft::WRL::RuntimeClass;
using Microsoft::WRL::RuntimeClassFlags;
using Microsoft::WRL::ClassicCom;

enum State { Waiting, Free, InUse, UnknownState };

class Reports final : public RuntimeClass<RuntimeClassFlags<ClassicCom>, IMFSensorActivitiesReportCallback, Microsoft::WRL::FtmBase> {
public:
    std::wstring device;
    std::atomic<int> state{Waiting};
    std::atomic<bool> contention{false};

    HRESULT STDMETHODCALLTYPE OnActivitiesReport(IMFSensorActivitiesReport* reports) override {
        ComPtr<IMFSensorActivityReport> report;
        ULONG count = 0;
        int next = UnknownState;
        if (reports && SUCCEEDED(reports->GetActivityReportByDeviceName(device.c_str(), &report))
                && report && SUCCEEDED(report->GetProcessCount(&count))) {
            next = Free;
            for (ULONG i = 0; i < count; ++i) {
                ComPtr<IMFSensorProcessActivity> activity;
                ULONG pid = 0;
                BOOL streaming = FALSE;
                if (FAILED(report->GetProcessActivity(i, &activity)) || !activity
                        || FAILED(activity->GetProcessId(&pid))
                        || FAILED(activity->GetStreamingState(&streaming))) {
                    next = UnknownState;
                    break;
                }
                if (streaming && pid != GetCurrentProcessId()) {
                    next = InUse;
                    break;
                }
            }
        }
        // Once another process streams, this burst must yield even if it stops
        // before the GUI thread polls the report.
        if (next == InUse) contention.store(true);
        state.store(next);
        return S_OK;
    }
};

struct Watch {
    ComPtr<Reports> callback;
    ComPtr<IMFSensorActivityMonitor> monitor;
    bool initialized = false;
    bool started = false;
    ~Watch() {
        if (started) monitor->Stop();
        monitor.Reset();
        callback.Reset();
        if (initialized) MFShutdown();
    }
};

extern "C" __declspec(dllexport) Watch* watch_start(const wchar_t* device) noexcept {
    try {
        auto raw = std::make_unique<Watch>();
        if (FAILED(MFStartup(MF_VERSION, MFSTARTUP_LITE))) return nullptr;
        raw->initialized = true;
        raw->callback = Make<Reports>();
        if (!raw->callback) return nullptr;
        raw->callback->device = device;
        if (FAILED(MFCreateSensorActivityMonitor(raw->callback.Get(), &raw->monitor))
                || FAILED(raw->monitor->Start())) return nullptr;
        raw->started = true;
        return raw.release();
    } catch (...) {
        return nullptr;
    }
}

extern "C" __declspec(dllexport) int watch_state(Watch* watch) noexcept {
    if (!watch) return UnknownState;
    return watch->callback->contention.load() ? InUse : watch->callback->state.load();
}

extern "C" __declspec(dllexport) void watch_close(Watch* watch) noexcept {
    delete watch;
}
