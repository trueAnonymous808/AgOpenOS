#include "box.hpp"

#include "pages.hpp"

#include "agiso_implement/implement_runtime.hpp"
#include "isobus/utility/system_timing.hpp"

#include <algorithm>
#include <cmath>
#include <iterator>

namespace box
{
	namespace
	{
		using Action = agiso::VtEvent::Action;
		using Type = agiso::VtEvent::Type;

		// ISO 11783-1, by Field::Kind: sprayers, fertilisers, planters and seeders, slurry and manure, not one of these
		constexpr std::uint8_t DEVICE_CLASSES[] = { 6, 5, 4, 25, 0 };
		// After the sections, on the page for trying the valves: the regulating valve to less pressure, and to more
		constexpr std::size_t LESS = MOST_SECTIONS, MORE = MOST_SECTIONS + 1;
		static_assert(std::size(DEVICE_CLASSES) == std::size(pages::KINDS), "a kind without its class");

		const pages::Pages &pages_in(const std::string &language)
		{
			return *std::find_if(std::begin(pages::PAGES), std::end(pages::PAGES) - 1, [&](const pages::Pages &p) { return language == p.language; });
		}
	}

	Box::Box(Board &boardToUse) :
	  board(boardToUse),
	  stored(Settings::read(boardToUse.kept())),
	  isSetUp(stored.has_value()),
	  now(stored.value_or(Settings())),
	  draft(now),
	  valves(now),
	  dose(now),
	  grains(now),
	  others(boardToUse.outputs() / RELAYS_OF_ONE),
	  page(pages::MAIN)
	{
	}

	agiso::Identity Box::identity() const
	{
		agiso::Identity id;
		id.manufacturerCode = 1407; // the one of AgIsoStack++, for what is built by oneself. For sale one needs one's own
		id.identityNumber = board.serial() & 0x1FFFFF;
		id.deviceClass = DEVICE_CLASSES[now[Field::Kind]];
		id.functionCode = static_cast<std::uint8_t>(isobus::NAME::Function::MachineControl);
		id.partNumber = "IMPLEMENT-BOX";
		id.serialNumber = std::to_string(board.serial());
		id.manufacturerName = "Built by its owner";
		id.hardwareId = "IMPLEMENT-BOX-1";
		id.softwareVersion = VERSION;
		id.productCode = "IMPLEMENT-BOX";
		id.productBrand = "Implement box";
		id.productModel = "Implement box";
		return id;
	}

	agiso::Capabilities Box::capabilities() const
	{
		agiso::Capabilities can;
		can.virtualTerminal = true;
		can.taskController = true;
		return can;
	}

	agiso::Geometry Box::geometry() const
	{
		agiso::Geometry g;
		const bool trailed = 0 != now[Field::Trailed];
		g.connector = trailed ? agiso::Connector::Drawbar : agiso::Connector::ThreePointMounted;
		g.connectorX_mm = trailed ? now[Field::Drawbar] * 10 : 0;
		g.boomX_mm = -now[Field::Behind] * 10;
		for (std::size_t i = 0; i < now.sections(); i++)
		{
			g.sections.push_back({ now.width_cm(i) * 10, 0 });
		}
		g.sectionControl = true;
		g.turnOnTime_ms = static_cast<std::uint16_t>(now[Field::OpensAfter] * 100);
		g.turnOffTime_ms = static_cast<std::uint16_t>(now[Field::ShutsAfter] * 100);
		g.workSwitch = 0 != now[Field::WorkSwitch];
		return g;
	}

	bool Box::read_work_switch()
	{
		return board.contact() == (1 == now[Field::WorkSwitch]);
	}

	void Box::enter_safe_state(agiso::SafeReason)
	{
		tried.reset();
		touched.reset();
		board.shaft(0);
		relaysObey = relays(valves.shut());
	}

	bool Box::relays(std::uint32_t on)
	{
		const bool own = board.relays(static_cast<std::uint16_t>(on & ((1U << board.outputs()) - 1U)));
		if (nullptr == runtime)
		{
			return own;
		}
		for (std::size_t i = 0; i < board.outputs(); i++)
		{
			notice(i, 0 != ((on >> i) & 1U), board.fault(i));
		}
		const std::vector<Ear::Heard> heard = ear.take();
		const std::uint32_t now_ms = isobus::SystemTiming::get_timestamp_ms(); // after that, so nothing was heard later than now
		const auto self = runtime->get_control_function();
		for (const Ear::Heard &answer : heard)
		{
			if (const auto noticed = others.heard(answer.frame, answer.from, self->get_address(), now_ms))
			{
				notice(noticed->relay, noticed->on, noticed->fault);
			}
		}
		bool sent = true;
		for (const Frame &order : others.orders(on, valves.alone(), valves.alone_ms(), now_ms))
		{
			sent = say(ORDER, order, self) && sent;
		}
		if (!sent)
		{
			others.again();
		}
		return own && others.obey(now.relays(), now_ms);
	}

	void Box::notice(std::size_t relay, bool on, Fault fault)
	{
		if (!faults.notice(relay, on, ((Fault::NoCurrent == fault) && valves.rests(relay)) ? Fault::None : fault))
		{
			return;
		}
		// Nothing comes out there. Switched off, it is not painted on the map either. The driver tries it again with its key
		const auto sections = valves.sections(relay);
		for (std::size_t i = sections.first; i < sections.second; i++)
		{
			if (runtime->get_section_selected(i))
			{
				runtime->select_section(i, false);
			}
		}
	}

	Fault Box::fault(std::size_t section) const
	{
		Fault worst = Fault::None;
		for (std::size_t relay = 0; relay < now.relays(); relay++)
		{
			const auto its = valves.sections(relay);
			if ((section >= its.first) && (section < its.second))
			{
				worst = std::max(worst, faults.of(relay));
			}
		}
		return worst;
	}

	Fault Box::fault_of_regulator() const
	{
		const auto pair = now.regulator();
		return pair.has_value() ? std::max(faults.of(*pair), faults.of(*pair + 1)) : Fault::None;
	}

	std::uint32_t Box::turning(int way) const
	{
		const auto pair = now.regulator();
		return (pair.has_value() && (0 != way)) ? (1U << (*pair + ((way > 0) ? 0 : 1))) : 0U;
	}

	bool Box::to_try(std::size_t number) const
	{
		return (number < now.sections()) || (now.regulator().has_value() && ((LESS == number) || (MORE == number)));
	}

	std::size_t Box::relays_there() const
	{
		return others.relays(isobus::SystemTiming::get_timestamp_ms());
	}

	void Box::on_start(agiso::ImplementRuntime &runtimeToUse)
	{
		runtime = &runtimeToUse;
		if (0 != now[Field::Language])
		{
			runtime->set_language(pages::PAGES[now[Field::Language] - 1].language);
		}
	}

	void Box::tick(const agiso::Inputs &in)
	{
		std::vector<bool> open = in.sections;
		if (!in.service)
		{
			tried.reset();
		}
		else if (tried.has_value())
		{
			open.assign(now.sections(), false);
			if (tried.value() < open.size())
			{
				open[tried.value()] = true;
			}
		}
		const bool weighs = in.service && grains.weighing();
		const auto sensor = board.sensor_ma();
		const bool sprays = std::find(open.begin(), open.end(), true) != open.end();
		int way = dose.update(now[Field::Dose], in.speed_kmh, sprays && in.operating, sensor, in.elapsed_s);
		const Grains::Felt felt{ board.impulses(), board.gate_v() };
		Grains::Orders orders;
		if (weighs)
		{
			orders = grains.weigh(felt, in.elapsed_s);
			open.assign(now.sections(), orders.open);
			if (!grains.weighing())
			{
				runtime->end_service();
			}
		}
		else if (in.service)
		{
			const int to = (LESS == tried) ? -1 : ((MORE == tried) ? 1 : 0);
			way = dose.by_hand(to, in.elapsed_s);
			orders.gate = grains.by_hand(to, felt, in.elapsed_s);
		}
		else
		{
			orders = grains.update(in.speed_kmh, in.operating ? open : std::vector<bool>(), felt, in.elapsed_s);
		}
		way += orders.gate; // only one of the two has such a motor
		if (in.operating && (Grains::State::Still == grains.state()))
		{
			runtime->request_operation(false); // nothing comes out, so it is not painted on the map either
		}
		if (worked && !in.operating)
		{
			Settings changed = now;
			if (grains.learnt(changed))
			{
				keep(changed);
			}
		}
		worked = in.operating;
		const bool obeyed = relaysObey;
		relaysObey = relays(valves.update(open, in.elapsed_s) | turning(way));
		if (relaysObey && !obeyed)
		{
			relaysObey = relays(valves.shut()); // what they missed nobody knows: a motor shuts its valve all the way again
		}
		board.shaft(relaysObey ? orders.shaft : 0.0f);
		if (!relaysObey)
		{
			runtime->request_operation(false); // it goes on asking them to shut, and works again only when somebody starts it
		}

		// An old terminal shows no letters but those of ISO 8859-1. English has no others
		const auto version = runtime->get_vt()->get_connected_vt_version();
		if (((isobus::VirtualTerminalClient::VTVersion::Version2OrOlder == version) || (isobus::VirtualTerminalClient::VTVersion::Version3 == version)) && pages_in(runtime->get_language()).wide)
		{
			runtime->set_language("en");
		}

		// The library looks at its clock before it hands over what the terminal said, and takes a word from the moment in between for one
		// that is weeks old: a finger that is still there had let go. So it hears of the finger here, when it has looked.
		if (touched.has_value() && relaysObey && runtime->begin_service(agiso::Service::WhileHeld))
		{
			tried = touched;
		}
		else if (stillHeld)
		{
			runtime->hold_service();
		}
		touched.reset();
		stillHeld = false;

		sinceShown_s += in.elapsed_s;
		sinceTold_s += in.elapsed_s;
		if (sinceTold_s > 2.0f)
		{
			unanswered.none(); // the library does not wait that long either
		}
		if (in.vtConnected && (sinceShown_s >= 0.2f) && !unanswered.any()) // often enough for eyes, and it spares the bus
		{
			sinceShown_s = 0;
			sinceTold_s = 0;
			room = 4;
			show(in);
			if (0 == room)
			{
				sinceShown_s = 1; // there may be more
			}
		}
	}

	// --- The pages ---------------------------------------------------------------------------------

	std::vector<std::string> Box::languages() const
	{
		std::vector<std::string> result;
		for (const pages::Pages &p : pages::PAGES)
		{
			result.emplace_back(p.language);
		}
		return result;
	}

	agiso::ObjectPool Box::object_pool(const std::string &language) const
	{
		const pages::Pages &p = pages_in(language);
		return { p.data, p.size, p.version };
	}

	void Box::on_vt_connected()
	{
		shown.clear();
		unanswered.none();
		page = pages::MAIN;
	}

	void Box::on_vt_event(const agiso::VtEvent &event)
	{
		sinceShown_s = 1; // what a finger does is answered at once: the next key it reaches for is on the next page
		if (Type::Number == event.type)
		{
			if ((event.objectId >= pages::FIELD) && (event.objectId < pages::FIELD + FIELDS))
			{
				const auto field = static_cast<Field>(event.objectId - pages::FIELD);
				shown[event.objectId] = event.value; // if it can not be, show() puts the old one back
				draft.set(field, static_cast<std::int64_t>(event.value) + limits(field).least);
				notKept = false;
				constexpr Field AT_ONCE[] = { Field::Dose, Field::Amount, Field::TryLong, Field::TryGate, Field::Caught, Field::TurnGives, Field::GateAt1, Field::GateGives1, Field::GateAt2, Field::GateGives2 };
				if (std::find(std::begin(AT_ONCE), std::end(AT_ONCE), field) != std::end(AT_ONCE))
				{
					Settings changed = now;
					changed.set(field, draft[field]);
					if (Field::Caught == field)
					{
						grains.weighed(changed);
					}
					keep(changed);
				}
			}
			return;
		}
		const bool pressed = Action::ButtonPressedOrLatched == event.action;
		const std::size_t test = static_cast<std::size_t>(event.key) - pages::KEY_TEST;
		if (test <= MORE)
		{
			// One at a time, and only as long as a finger is on it
			if (pressed && isSetUp && relaysObey && to_try(test) && (pages::TEST == page) && !tried.has_value() && !touched.has_value())
			{
				touched = test; // tick() begins it
			}
			else if ((tried == test) || (touched == test))
			{
				if (Action::ButtonStillHeld == event.action)
				{
					stillHeld = true;
				}
				else if (!pressed)
				{
					touched.reset();
					runtime->end_service();
				}
			}
		}
		else if (pressed)
		{
			key(event.key);
		}
	}

	bool Box::keep(const Settings &changed)
	{
		for (std::size_t i = 0; i < FIELDS; i++)
		{
			const auto field = static_cast<Field>(i);
			if (changed[field] != now[field])
			{
				draft.set(field, changed[field]); // and what else stands on the pages waits for the key
			}
		}
		now = changed;
		return !isSetUp || board.keep(now.write());
	}

	void Box::weigh()
	{
		if (grains.weighing())
		{
			runtime->end_service();
		}
		else if (isSetUp && relaysObey && grains_too() && (pages::WEIGH == page) && runtime->begin_service(agiso::Service::WhileScreenShown))
		{
			grains.begin_weighing();
		}
	}

	void Box::key(std::uint8_t number)
	{
		if ((pages::KEY_WEIGH != number) && grains.weighing())
		{
			runtime->end_service(); // whatever the driver wants now, it is not that
		}
		const std::size_t section = static_cast<std::size_t>(number) - pages::KEY_SECTION;
		if (section < now.sections())
		{
			runtime->select_section(section, !runtime->get_section_selected(section));
			return;
		}
		switch (number)
		{
			case pages::KEY_START:
				if (isSetUp && relaysObey && (pages::MAIN == page) && !(grains_too() && (Grains::State::NotWeighed == grains.state())))
				{
					grains.again();
					runtime->request_operation(true); // not while anything speaks against it
				}
				break;
			case pages::KEY_STOP:
				runtime->request_operation(false);
				break;
			case pages::KEY_SETUP:
				page = runtime->get_operating() ? page : pages::MACHINE;
				break;
			case pages::KEY_NEXT:
				page = ((page < pages::MACHINE) || (page >= (grains_too() ? pages::WEIGH : pages::TEST))) ? pages::MACHINE : static_cast<std::uint16_t>(page + 1);
				break;
			case pages::KEY_WEIGH:
				weigh();
				break;
			case pages::KEY_SAVE:
				save();
				break;
			case pages::KEY_BACK:
				page = pages::MAIN;
				draft = now;
				notKept = false;
				break;
			default:
				break;
		}
	}

	void Box::save()
	{
		if (runtime->get_operating() || !draft.possible(relays_there()))
		{
			return;
		}
		if (isSetUp && (draft == now))
		{
			page = pages::MAIN;
			return;
		}
		notKept = !board.keep(draft.write());
		if (!notKept)
		{
			// Its name on the bus, its description and its valves follow from the settings: all of it begins anew
			board.restart();
		}
	}

	std::uint16_t Box::note() const
	{
		if (notKept)
		{
			return pages::TEXT_NOT_KEPT;
		}
		if (!draft.possible(relays_there()))
		{
			return pages::TEXT_RELAYS;
		}
		if (!isSetUp || !(draft == now))
		{
			return pages::TEXT_UNSAVED;
		}
		const bool looks = (pages::TEST == page) || (pages::DOSE == page) || (pages::WEIGH == page);
		switch (looks ? now.holds() : Holds::Driver)
		{
			case Holds::Pressure:
				return dose.bar().has_value() ? pages::NOTHING : pages::TEXT_NO_SENSOR;
			case Holds::Gate:
				if (pages::WEIGH != page)
				{
					return Grains::answers(board.gate_v()) ? pages::NOTHING : pages::TEXT_NO_GATE_SENSOR; // where its ends are is set just here
				}
				return grains.gate().has_value() ? ((Grains::State::NotWeighed != grains.state()) ? word_of_dose() : pages::NOTHING) : pages::TEXT_NO_GATE_SENSOR;
			case Holds::Shaft:
				return !board.impulses().has_value() ? pages::TEXT_NO_SHAFT : (((pages::WEIGH == page) && (Grains::State::NotWeighed != grains.state())) ? word_of_dose() : pages::NOTHING);
			default:
				return pages::NOTHING;
		}
	}

	std::uint16_t Box::word_of_dose() const
	{
		const bool gate = Holds::Gate == now.holds();
		if (Fault::None != fault_of_regulator())
		{
			return gate ? pages::TEXT_GATE_WIRE : pages::TEXT_REGULATOR_WIRE;
		}
		switch (grains_too() ? grains.state() : dose.state())
		{
			case Dose::State::Faster:
				return pages::TEXT_FASTER;
			case Dose::State::Slower:
				return pages::TEXT_SLOWER;
			case Dose::State::NoSensor:
				return !grains_too() ? pages::TEXT_NO_SENSOR : (gate ? pages::TEXT_NO_GATE_SENSOR : pages::TEXT_NO_SHAFT);
			case Dose::State::NotReached:
				return !grains_too() ? pages::TEXT_NOT_REACHED : (gate ? pages::TEXT_GATE_NOT_REACHED : pages::TEXT_SHAFT_SLOW);
			case Dose::State::Backwards:
				return gate ? pages::TEXT_GATE_BACKWARDS : pages::TEXT_BACKWARDS;
			case Dose::State::Still:
				return pages::TEXT_SHAFT_STANDS;
			case Dose::State::NotWeighed:
				return pages::TEXT_NOT_WEIGHED;
			default:
				return pages::NOTHING;
		}
	}

	void Box::show(const agiso::Inputs &in)
	{
		constexpr std::uint16_t PAGE_COUNT = pages::WEIGH - pages::MAIN + 1;
		tell_page();
		for (std::uint16_t i = 0; i < PAGE_COUNT; i++) // first what the driver looks at, and then the pages that come after it, so that they are ready
		{
			fill(static_cast<std::uint16_t>(pages::MAIN + (page - pages::MAIN + i) % PAGE_COUNT), in);
		}
	}

	void Box::fill(std::uint16_t which, const agiso::Inputs &in)
	{
		if (pages::MAIN != which)
		{
			tell(pages::NOTE, note());
			tell_visible(pages::WEIGH_DOT, grains_too());
		}
		if (pages::MAIN == which)
		{
			std::uint16_t state = pages::TEXT_WORKING;
			if (!relaysObey)
			{
				state = pages::TEXT_NO_RELAYS;
			}
			else if (!isSetUp)
			{
				state = pages::TEXT_SET_UP;
			}
			else if (runtime->get_reason_active(agiso::SafeReason::StopAll))
			{
				state = pages::TEXT_STOPPED;
			}
			else if (runtime->get_reason_active(agiso::SafeReason::TractorLost))
			{
				state = pages::TEXT_NO_SPEED;
			}
			else if (!in.operating)
			{
				state = pages::TEXT_OFF;
			}
			else if (!in.inWorkPosition)
			{
				state = pages::TEXT_LIFTED;
			}
			tell(pages::STATE, state);
			tell(pages::KIND, pages::KINDS[now[Field::Kind]]);
			const bool oneLine = now.sections() <= 8; // of sections: the dose stands under them
			const std::uint16_t row = grains_too() ? pages::KILO_ROW : ((Holds::Pressure == now.holds()) ? pages::DOSE_ROW : pages::NOTHING);
			tell(pages::DOSE_HIGH, oneLine ? row : pages::NOTHING);
			tell(pages::DOSE_LOW, oneLine ? pages::NOTHING : row);
			if (pages::DOSE_ROW == row)
			{
				tell_field(static_cast<std::size_t>(Field::Dose));
				tell(pages::LITRES, static_cast<std::uint32_t>(std::lround(std::min(dose.litres_ha().value_or(0.0f), 9999.0f))));
				tell_pressure();
				tell_speeds(dose.speeds(now[Field::Dose]), in.speed_kmh);
			}
			else if (pages::KILO_ROW == row)
			{
				tell_field(static_cast<std::size_t>(Field::Amount));
				tell(pages::KILOS, static_cast<std::uint32_t>(std::lround(std::min(grains.kg_ha().value_or(0.0f), 9999.9f) * 10.0f)));
				tell(pages::HOW, (Holds::Gate == now.holds()) ? pages::BY_OPENING : pages::BY_TURNS);
				tell_grains();
				tell_speeds(grains.speeds(), in.speed_kmh);
			}
			tell(pages::MODE, (agiso::SectionSource::TaskController == in.sectionSource) ? pages::TEXT_AUTOMATIC : pages::TEXT_BY_HAND);
			tell(pages::SPEED, static_cast<std::uint32_t>(std::lround(in.speed_kmh.value_or(0.0f) * 10.0f)));
			constexpr std::uint16_t OPEN[] = { pages::OPEN, pages::OPEN_GRAINS, pages::OPEN_GRAINS, pages::OPEN, pages::OPEN_OTHER }; // by kind: what comes out of it
			static_assert(std::size(OPEN) == std::size(pages::KINDS), "a kind without its picture");
			Fault worst = Fault::None;
			for (std::size_t i = 0; i < MOST_SECTIONS; i++)
			{
				if (i < now.sections())
				{
					const Fault its = fault(i);
					worst = std::max(worst, its);
					tell(static_cast<std::uint16_t>(pages::SECTION + i), (Fault::None != its) ? pages::FAULTY : (!runtime->get_section_selected(i) ? pages::SWITCHED_OFF : (in.sections[i] ? OPEN[now[Field::Kind]] : pages::SHUT)));
				}
				tell_visible(static_cast<std::uint16_t>(pages::SECTION_ROW + i), i < now.sections());
			}
			constexpr std::uint16_t WORDS[] = { pages::NOTHING, pages::TEXT_NO_CURRENT, pages::TEXT_SHORT, pages::TEXT_STAYS_ON };
			const std::uint16_t word = (Fault::None != worst) ? WORDS[static_cast<std::size_t>(worst)] : word_of_dose(); // what is wrong with a valve comes first
			tell(pages::FAULT, word);
		}
		else if (pages::WIDTHS == which)
		{
			for (std::size_t i = 0; i < MOST_SECTIONS; i++)
			{
				if (i < draft.sections())
				{
					tell_field(static_cast<std::size_t>(Field::Width1) + i);
				}
				tell_visible(static_cast<std::uint16_t>(pages::WIDTH_ROW + i), i < draft.sections());
			}
		}
		else if (pages::TEST == which)
		{
			tell(pages::LOWERED, (0 == now[Field::WorkSwitch]) ? pages::NOTHING : (in.inWorkPosition ? pages::TEXT_YES : pages::TEXT_NO));
			for (std::size_t i = 0; i < MOST_SECTIONS; i++)
			{
				tell_visible(static_cast<std::uint16_t>(pages::TEST_ROW + i), i < now.sections());
			}
			if (const auto pair = now.regulator())
			{
				tell(pages::MORE_OUTPUT, static_cast<std::uint32_t>(*pair + 1)); // where its motor is to be joined
				tell(pages::LESS_OUTPUT, static_cast<std::uint32_t>(*pair + 2));
				tell_pressure();
				tell_grains();
			}
			tell_visible(pages::REGULATOR_ROW, Holds::Pressure == now.holds());
			tell_visible(pages::GATE_ROW, Holds::Gate == now.holds());
		}
		else if (pages::WEIGH == which)
		{
			if (!grains_too())
			{
				return; // nobody gets there
			}
			const bool gate = Holds::Gate == now.holds();
			tell_visible(gate ? pages::WEIGH_GATE : pages::WEIGH_SHAFT, true);
			for (const Field field : { Field::TryLong, Field::TryGate, Field::Caught, Field::TurnGives, Field::GateAt1, Field::GateGives1, Field::GateAt2, Field::GateGives2 })
			{
				tell_field(static_cast<std::size_t>(field));
			}
			tell(pages::WEIGH_SIGN, grains.weighing() ? pages::WEIGH_STOP : pages::WEIGH_GO);
			tell(pages::GAVE, static_cast<std::uint32_t>(std::lround(grains.gave() * 10)));
			tell(pages::GAVE_PART, static_cast<std::uint32_t>(std::lround(std::min(1.0, grains.gave() / now[Field::TryLong]) * 100)));
			tell_grains();
			tell_speeds(grains.speeds(), in.speed_kmh);
		}
		else
		{
			for (std::size_t i = 0; i < FIELDS; i++)
			{
				if (((i < static_cast<std::size_t>(Field::Width1)) || (i > static_cast<std::size_t>(Field::Width16))) && (i < static_cast<std::size_t>(Field::TryLong) || i > static_cast<std::size_t>(Field::DriveMost)) && (static_cast<std::size_t>(Field::Dose) != i) && (static_cast<std::size_t>(Field::Amount) != i))
				{
					tell_field(i);
				}
			}
			for (std::uint16_t i = 0; i <= static_cast<std::uint16_t>(Holds::Gate); i++) // what there is to set for the one that is chosen there
			{
				tell_visible(static_cast<std::uint16_t>(pages::HOLDS_ROWS + i), static_cast<std::int32_t>(i) == draft[Field::Regulator]);
			}
			tell_grains();
		}
	}

	// Only what has changed, and it counts as shown only when it was sent.

	template<typename Send>
	void Box::tell(std::uint16_t object, std::uint32_t value, Send send)
	{
		const auto before = shown.find(object);
		if ((0 == room) || ((shown.end() != before) && (before->second == value)))
		{
			return;
		}
		unanswered.one_more();
		if (send())
		{
			shown[object] = value;
			room--;
		}
		else
		{
			unanswered.one_less();
		}
	}

	void Box::tell(std::uint16_t object, std::uint32_t value)
	{
		tell(object, value, [&]() { return runtime->get_vt()->send_change_numeric_value(object, value); });
	}

	void Box::tell_pressure()
	{
		tell(pages::PRESSURE, static_cast<std::uint32_t>(std::lround(dose.bar().value_or(0.0f) * 10.0f)));
	}

	void Box::tell_grains()
	{
		tell(pages::TURNS, static_cast<std::uint32_t>(std::lround(grains.rpm())));
		tell(pages::OPENED, static_cast<std::uint32_t>(std::lround(grains.gate().value_or(0.0f) * 100.0f)));
		tell(pages::GATE_V, static_cast<std::uint32_t>(std::lround(std::max(board.gate_v().value_or(0.0f), 0.0f) * 100.0f)));
	}

	void Box::tell_speeds(const Dose::Speeds &speeds, std::optional<float> speed_kmh)
	{
		tell(pages::SLOWEST, static_cast<std::uint32_t>(std::lround(std::min(speeds.slowest_kmh, 99.9f) * 10.0f)));
		tell(pages::FASTEST, static_cast<std::uint32_t>(std::lround(std::min(speeds.fastest_kmh, 99.9f) * 10.0f)));
		tell(pages::ROOM, static_cast<std::uint32_t>(std::lround(speeds.part(speed_kmh) * pages::ROOM_MOST)));
	}

	void Box::tell_field(std::size_t number)
	{
		const auto field = static_cast<Field>(number);
		tell(static_cast<std::uint16_t>(pages::FIELD + number), static_cast<std::uint32_t>(draft[field] - limits(field).least));
	}

	void Box::tell_visible(std::uint16_t object, bool visible)
	{
		using Command = isobus::VirtualTerminalClient::HideShowObjectCommand;
		tell(object, visible ? 1U : 0U, [&]() { return runtime->get_vt()->send_hide_show_object(object, visible ? Command::ShowObject : Command::HideObject); });
	}

	void Box::tell_page()
	{
		constexpr std::uint16_t WORKING_SET = 0;
		tell(WORKING_SET, page, [&]() { return runtime->get_vt()->send_change_active_mask(WORKING_SET, page); });
	}
}
