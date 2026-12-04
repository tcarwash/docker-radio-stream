from pathlib import Path
root=Path('/ragtime/app/src')
p=root/'MainFrame.h'; s=p.read_text()
assert '    StationPrefs prefs_;' in s
s=s.replace('    StationPrefs prefs_;','''    StationPrefs prefs_;
    // Local receive location for the opt-in streaming desktop. Never changes
    // the configured station identity or its outgoing locator.
    std::string receiverHome_;
    const std::string& receiveHome() const { return receiverHome_.empty() ? prefs_.locator : receiverHome_; }
    void pollReceiverHome();''',1)
p.write_text(s)
p=root/'MainFrame.cpp'; s=p.read_text()
s='#include <ctime>\n#include <cstdlib>\n'+s
for item in ('stations_.setHome','globus_->setHome','recent_->setHome'):
    s=s.replace(item+'(prefs_.locator)',item+'(receiveHome())')
s=s.replace('globus::locatorCentre(prefs_.locator, home)','globus::locatorCentre(receiveHome(), home)')
assert 'void MainFrame::onClock()\n{' in s
s=s.replace('void MainFrame::onClock()\n{','''void MainFrame::pollReceiverHome()
{
    const char* path = std::getenv("RAGTIME_RX_GRID_FILE");
    if (!path || !*path) return;
    std::string next;
    long long until = 0;
    std::ifstream f(path);
    if (!(f >> next >> until) || until <= static_cast<long long>(std::time(nullptr)))
        next.clear();
    else
    {
        next = globus::tidyLocator(next);
        if (next.size() != 4 && next.size() != 6) next.clear();
    }
    if (next == receiverHome_) return;
    receiverHome_ = next;
    stations_.setHome(receiveHome());
    globus_->setHome(receiveHome());
    recent_->setHome(receiveHome());
    refreshStations();
    refreshRecent(true);
}

void MainFrame::onClock()
{
    pollReceiverHome();''',1)
# Keep the existing map home override separate from reporting. Reporting
# uses the upstream plugin API, with a local fail-closed attribution gate.
needle='    spot::Heard h;\n'
assert needle in s
s=s.replace(needle,'''    std::string remoteMode;
    if (const char* path = std::getenv("RAGTIME_RX_GRID_FILE"))
    {
        (void)path;
        std::string grid;
        uint64_t hz = 0, ready = 0;
        int width = 0;
        double until = 0;
        std::ifstream f("/run/radio/kiwi-rig-state");
        const auto now = HostConnection::nowMs();
        if (!(f >> grid >> hz >> remoteMode >> width >> ready >> until)
            || now / 1000.0 >= until || e.atMs < ready * 1000
            || e.dialHz != hz || !plugins_
            || plugins_->reportLocatorBy() != "receiver-location"
            || plugins_->reportLocator() != grid
            || (remoteMode != "USB" && remoteMode != "LSB" && remoteMode != "AM"))
            return;
        // The callback schedules applySpotting; synchronize the receiver
        // snapshot before queueing, including on equal-frequency handoffs.
        applySpotting();
    }
    spot::Heard h;
''',1)
needle='    h.locator = e.locator;'
assert needle in s
s=s.replace(needle,'''    if (!remoteMode.empty()) h.sideband = spot::sidebandOf(remoteMode);
    h.locator = e.locator;''',1)
p.write_text(s)
