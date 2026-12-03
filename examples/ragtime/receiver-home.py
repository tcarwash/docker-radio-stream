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
# Never attribute rotated receiver spots to the configured home station.
s=s.replace('if (!spots_ || link_.plainKiss()', 'if (!receiverHome_.empty() || !spots_ || link_.plainKiss()',1)
p.write_text(s)
