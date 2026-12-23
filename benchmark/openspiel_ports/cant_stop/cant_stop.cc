// OpenSpiel port of the MIT-licensed TabletopGames CantStop rules.
// See README.md for the TAG source and the scope of this port.

#include <algorithm>
#include <array>
#include <memory>
#include <numeric>
#include <string>
#include <utility>
#include <vector>

#include "open_spiel/observer.h"
#include "open_spiel/spiel.h"

namespace open_spiel {
namespace {

constexpr int kTracks = 11;
constexpr int kSides = 6;
constexpr int kRollOutcomes = kSides * kSides * kSides * kSides;
constexpr int kHorizon = 10000;
constexpr int kPass = 0;
constexpr int kRoll = 1;
constexpr int kBust = 2;
constexpr int kFirstSingle = 3;
constexpr int kFirstPair = kFirstSingle + kTracks;
constexpr int kNumActions = kFirstPair + kTracks * (kTracks + 1) / 2;
constexpr std::array<int, kTracks> kHeights{2, 4, 6, 8, 10, 12, 10, 8, 6, 4, 2};
constexpr int kObservationSize = 4 * kTracks + 4 + 2;
enum class Phase { kDecision, kChance, kAllocation };

inline Action PairAction(int a, int b) {
  return kFirstPair + b * (b + 1) / 2 + a;
}

std::pair<int, int> PairColumns(Action action) {
  int index = action - kFirstPair;
  int upper = 0;
  while (index > upper) index -= ++upper;
  return {index, upper};
}

std::array<int, 4> RollValues(Action action) {
  std::array<int, 4> dice;
  for (auto it = dice.rbegin(); it != dice.rend(); ++it) {
    *it = action % kSides + 1;
    action /= kSides;
  }
  return dice;
}

const GameType kGameType{
    "tag_cant_stop",
    "Can't Stop (TAG rules, two-player)",
    GameType::Dynamics::kSequential,
    GameType::ChanceMode::kExplicitStochastic,
    GameType::Information::kPerfectInformation,
    GameType::Utility::kZeroSum,
    GameType::RewardModel::kTerminal,
    2, 2, false, false, true, true, {}};

class CantStopState final : public State {
 public:
  explicit CantStopState(std::shared_ptr<const Game> game) : State(game) {}

  Player CurrentPlayer() const override {
    if (IsTerminal()) return kTerminalPlayerId;
    return phase_ == Phase::kChance ? kChancePlayerId : turn_;
  }

  bool IsTerminal() const override {
    // Complete any pending roll before the emergency draw horizon.
    return winner_ >= 0 ||
           (decisions_ >= kHorizon && phase_ != Phase::kChance);
  }

  std::vector<double> Returns() const override {
    if (winner_ < 0) return {0, 0};
    return winner_ == 0 ? std::vector<double>{1, -1}
                        : std::vector<double>{-1, 1};
  }

  std::unique_ptr<State> Clone() const override {
    return std::make_unique<CantStopState>(*this);
  }

  std::vector<std::pair<Action, double>> ChanceOutcomes() const override {
    if (phase_ != Phase::kChance) return {};
    std::vector<std::pair<Action, double>> outcomes;
    outcomes.reserve(kRollOutcomes);
    for (int i = 0; i < kRollOutcomes; ++i) {
      outcomes.emplace_back(i, 1.0 / kRollOutcomes);
    }
    return outcomes;
  }

  std::vector<Action> LegalActions() const override {
    if (IsTerminal()) return {};
    if (phase_ == Phase::kDecision) return {kPass, kRoll};
    if (phase_ == Phase::kChance) {
      std::vector<Action> rolls(kRollOutcomes);
      std::iota(rolls.begin(), rolls.end(), 0);
      return rolls;
    }

    std::vector<Action> actions;
    std::array<bool, kTracks> singles{};
    for (int partner = 1; partner < 4; ++partner) {
      int a = dice_[0] + dice_[partner] - 2;
      int b = dice_[1 + partner % 3] + dice_[1 + (partner + 1) % 3] - 2;
      if (a > b) std::swap(a, b);
      const bool first = CanAdvance(a, a == b ? 2 : 1);
      const bool second = CanAdvance(b, 1);
      const int needed = (temporary_[a] == 0) +
                         (a != b && temporary_[b] == 0);
      if (first && second && needed <= 3 - active_) {
        actions.push_back(PairAction(a, b));
      } else {
        // TAG offers singles from each failed pairing even when a different
        // pairing has a valid two-column allocation.
        singles[a] = CanAdvance(a, 1) && (temporary_[a] > 0 || active_ < 3);
        singles[b] = CanAdvance(b, 1) && (temporary_[b] > 0 || active_ < 3);
      }
    }
    for (int i = 0; i < kTracks; ++i) {
      if (singles[i]) actions.push_back(kFirstSingle + i);
    }
    if (actions.empty()) return {kBust};
    std::sort(actions.begin(), actions.end());
    actions.erase(std::unique(actions.begin(), actions.end()), actions.end());
    return actions;
  }

  std::string ActionToString(Player player, Action action) const override {
    if (player == kChancePlayerId) {
      const auto dice = RollValues(action);
      return absl::StrCat("Dice ", dice[0], " ", dice[1], " ", dice[2], " ", dice[3]);
    }
    if (action == kPass) return "cs:pass";
    if (action == kRoll) return "cs:roll";
    if (action == kBust) return "cs:bust";
    if (action < kFirstPair) return absl::StrCat("cs:use:", action - kFirstSingle + 2);
    const auto [a, b] = PairColumns(action);
    return absl::StrCat("cs:use:", a + 2, "+", b + 2);
  }

  std::string ToString() const override {
    std::string text = absl::StrCat("turn ", turn_, " phase ", static_cast<int>(phase_),
                                   " dice");
    for (int face : dice_) absl::StrAppend(&text, " ", face);
    absl::StrAppend(&text, "\ncolumn height p0 p1 temporary closed");
    for (int i = 0; i < kTracks; ++i) {
      absl::StrAppend(&text, "\n", i + 2, " ", kHeights[i], " ", banked_[0][i],
                      " ", banked_[1][i], " ", temporary_[i], " ",
                      static_cast<int>(closed_[i]));
    }
    return text;
  }

  std::string ObservationString(Player player) const override {
    return ToString();
  }

  void ObservationTensor(Player player, absl::Span<float> values) const override {
    SPIEL_CHECK_EQ(values.size(), kObservationSize);
    auto out = values.begin();
    out = std::copy(banked_[0].begin(), banked_[0].end(), out);
    out = std::copy(banked_[1].begin(), banked_[1].end(), out);
    out = std::copy(temporary_.begin(), temporary_.end(), out);
    out = std::copy(closed_.begin(), closed_.end(), out);
    out = std::copy(dice_.begin(), dice_.end(), out);
    *out++ = turn_;
    *out = static_cast<int>(phase_);
  }

 protected:
  void DoApplyAction(Action action) override {
    if (phase_ == Phase::kChance) {
      SPIEL_CHECK_GE(action, 0);
      SPIEL_CHECK_LT(action, kRollOutcomes);
      dice_ = RollValues(action);
      phase_ = Phase::kAllocation;
      return;
    }
    ++decisions_;
    if (action == kRoll) {
      phase_ = Phase::kChance;
      return;
    }
    if (action == kPass || action == kBust) {
      if (action == kPass) Bank();
      temporary_.fill(0);
      active_ = 0;
      if (winner_ < 0) turn_ = 1 - turn_;
    } else if (action < kFirstPair) {
      Advance(action - kFirstSingle);
    } else {
      const auto [a, b] = PairColumns(action);
      Advance(a);
      Advance(b);
    }
    phase_ = Phase::kDecision;
  }

 private:
  int Position(int column) const {
    return std::max(banked_[turn_][column], temporary_[column]);
  }

  bool CanAdvance(int column, int by) const {
    return !closed_[column] && Position(column) + by <= kHeights[column];
  }

  void Advance(int column) {
    if (temporary_[column] == 0) ++active_;
    temporary_[column] = Position(column) + 1;
  }

  void Bank() {
    for (int i = 0; i < kTracks; ++i) {
      if (temporary_[i] == 0) continue;
      banked_[turn_][i] = temporary_[i];
      if (temporary_[i] == kHeights[i]) {
        closed_[i] = true;
        if (++score_[turn_] >= 3) winner_ = turn_;
      }
    }
  }

  Phase phase_ = Phase::kDecision;
  Player turn_ = 0;
  Player winner_ = -1;
  int decisions_ = 0;
  int active_ = 0;
  std::array<int, 2> score_{};
  std::array<int, 4> dice_{};
  std::array<bool, kTracks> closed_{};
  std::array<int, kTracks> temporary_{};
  std::array<std::array<int, kTracks>, 2> banked_{};
};

class CantStopGame final : public Game {
 public:
  explicit CantStopGame(const GameParameters& parameters)
      : Game(kGameType, parameters) {}

  int NumDistinctActions() const override { return kNumActions; }
  int MaxChanceOutcomes() const override { return kRollOutcomes; }
  int MaxChanceNodesInHistory() const override { return kHorizon; }
  int MaxGameLength() const override { return kHorizon; }
  int NumPlayers() const override { return 2; }
  double MinUtility() const override { return -1; }
  double MaxUtility() const override { return 1; }
  absl::optional<double> UtilitySum() const override { return 0; }
  std::vector<int> ObservationTensorShape() const override {
    return {kObservationSize};
  }

  std::unique_ptr<State> NewInitialState() const override {
    return std::make_unique<CantStopState>(shared_from_this());
  }
};

REGISTER_SPIEL_GAME(kGameType, [](const GameParameters& parameters) {
  return std::make_shared<const CantStopGame>(parameters);
});
RegisterSingleTensorObserver single_tensor(kGameType.short_name);

}  // namespace
}  // namespace open_spiel
