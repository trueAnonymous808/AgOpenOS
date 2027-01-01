#include "network.hpp"
#include "guests.hpp"

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_eth.h"
#include "esp_eth_mac_openeth.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "mdns.h"
#include "nvs.h"

#include <array>
#include <cstdlib>

namespace
{
	constexpr const char *TAG = "network";
	constexpr std::uint16_t AGIO = 8888; ///< Here the boards of a tractor listen

	std::shared_ptr<box::Crossing> crossing;
	network::Chip chip;
	esp_netif_t *net = nullptr;
	using Three = std::array<std::uint8_t, 3>;

	Three kept()
	{
		Three it = { 192, 168, 5 };
		nvs_handle_t memory;
		if (ESP_OK == nvs_open("box", NVS_READONLY, &memory))
		{
			Three found = it;
			std::size_t size = found.size();
			if ((ESP_OK == nvs_get_blob(memory, "network", found.data(), &size)) && (found.size() == size))
			{
				it = found;
			}
			nvs_close(memory);
		}
		return it;
	}

	void keep(const Three &it)
	{
		nvs_handle_t memory;
		if (ESP_OK == nvs_open("box", NVS_READWRITE, &memory))
		{
			if ((ESP_OK != nvs_set_blob(memory, "network", it.data(), it.size())) || (ESP_OK != nvs_commit(memory)))
			{
				ESP_LOGE(TAG, "The network could not be kept");
			}
			nvs_close(memory);
		}
	}

	void live_in(const Three &it)
	{
		esp_netif_ip_info_t here = {};
		here.ip.addr = ESP_IP4TOADDR(it[0], it[1], it[2], network::HERE);
		here.netmask.addr = ESP_IP4TOADDR(255, 255, 255, 0);
		ESP_ERROR_CHECK_WITHOUT_ABORT(esp_netif_set_ip_info(net, &here));
		ESP_LOGI(TAG, "The address: " IPSTR, IP2STR(&here.ip));
	}

	void plugged(void *, esp_event_base_t, std::int32_t what, void *)
	{
		if (ETHERNET_EVENT_CONNECTED == what)
		{
			ESP_LOGI(TAG, "The cable is in");
		}
		else if (ETHERNET_EVENT_DISCONNECTED == what)
		{
			ESP_LOGW(TAG, "The cable is out");
			crossing->all_left("the cable is out"); // what they said before must not come late
		}
	}

	bool began(esp_err_t error, const char *what)
	{
		if (ESP_OK != error)
		{
			ESP_LOGE(TAG, "No network, only the ISOBUS cable: %s: %s", what, esp_err_to_name(error));
		}
		return ESP_OK == error;
	}

	bool start()
	{
		eth_mac_config_t mac_config = ETH_MAC_DEFAULT_CONFIG();
		eth_phy_config_t phy_config = ETH_PHY_DEFAULT_CONFIG();
		phy_config.phy_addr = 1;
#ifdef CONFIG_ETH_USE_OPENETH
		// The imitation of the processor has this one
		phy_config.reset_gpio_num = -1;
		phy_config.autonego_timeout_ms = 100;
		esp_eth_mac_t *mac = esp_eth_mac_new_openeth(&mac_config);
		// When a cable is plugged in again, this driver goes on with the next of its buffers but the imitated chip begins with the first:
		// from then on nearly everything that comes is late or lost. So the chip is switched on with the first cable, and stays on. The W5500
		// has no such buffers
		mac->set_link = [](esp_eth_mac_t *self, eth_link_t link) -> esp_err_t { return (ETH_LINK_UP == link) ? self->start(self) : ESP_OK; };
		// It has no wire that resets it, either. When the box begins anew it would go on with what it hears, in the memory of a program that is only just
		// starting: with talk on the cable that hung after one or two times
		static esp_eth_mac_t *running = nullptr;
		running = mac;
		if (!began(esp_register_shutdown_handler([] { running->stop(running); }), "its end"))
		{
			return false;
		}
		esp_eth_phy_t *phy = esp_eth_phy_new_dp83848(&phy_config);
#else
		const esp_err_t interrupts = gpio_install_isr_service(0);
		if ((ESP_ERR_INVALID_STATE != interrupts) && !began(interrupts, "interrupts"))
		{
			return false;
		}
		spi_bus_config_t bus = {};
		bus.mosi_io_num = chip.mosi;
		bus.miso_io_num = chip.miso;
		bus.sclk_io_num = chip.clock;
		bus.quadwp_io_num = -1;
		bus.quadhd_io_num = -1;
		if (!began(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO), "SPI"))
		{
			return false;
		}
		spi_device_interface_config_t device = {};
		device.clock_speed_hz = 20 * 1000 * 1000;
		device.spics_io_num = chip.select;
		device.queue_size = 20;
		eth_w5500_config_t w5500 = ETH_W5500_DEFAULT_CONFIG(SPI2_HOST, &device);
		w5500.int_gpio_num = chip.interrupt;
		phy_config.reset_gpio_num = chip.reset;
		esp_eth_mac_t *mac = esp_eth_mac_new_w5500(&w5500, &mac_config);
		esp_eth_phy_t *phy = esp_eth_phy_new_w5500(&phy_config);
#endif
		esp_eth_config_t config = ETH_DEFAULT_CONFIG(mac, phy);
		esp_eth_handle_t driver = nullptr;
		if (!began(esp_eth_driver_install(&config, &driver), "the chip"))
		{
			return false;
		}
		std::uint8_t address[6] = {};
		if (!began(esp_read_mac(address, ESP_MAC_ETH), "its address") || !began(esp_eth_ioctl(driver, ETH_CMD_S_MAC_ADDR, address), "its address"))
		{
			return false;
		}
		const esp_netif_config_t as_usual = ESP_NETIF_DEFAULT_ETH();
		net = esp_netif_new(&as_usual);
		if (!began(esp_netif_attach(net, esp_eth_new_netif_glue(driver)), "the glue") || !began(esp_netif_dhcpc_stop(net), "a fixed address"))
		{
			return false;
		}
#ifdef CONFIG_ETH_USE_OPENETH
		// This driver keeps 1.5 kB for everything that comes, however short it is, and that of the W5500 as much as came. A burst of short messages
		// took 35 kB for a moment that the real box never needs: so the rest is given back here
		const auto as_long_as_it_is = [](esp_eth_handle_t, std::uint8_t *buffer, std::uint32_t length, void *to) -> esp_err_t {
			void *small = realloc(buffer, length);
			return esp_netif_receive(static_cast<esp_netif_t *>(to), (nullptr != small) ? small : buffer, length, nullptr);
		};
		if (!began(esp_eth_update_input_path(driver, as_long_as_it_is, net), "what comes in"))
		{
			return false;
		}
#endif
		live_in(kept());
		return began(esp_event_handler_register(ETH_EVENT, ESP_EVENT_ANY_ID, plugged, nullptr), "events") && began(esp_eth_start(driver), "the start");
	}

	/// So the screen shows it in its list, and nobody has to type the address
	void tell_the_screen()
	{
		if (began(mdns_init(), "its name"))
		{
			mdns_hostname_set("implement-box");
			mdns_instance_name_set("Implement box");
			mdns_txt_item_t version = { "v", "1" };
			mdns_service_add(nullptr, "_aowlink", "_tcp", box::Guests::SCREEN, &version, 1);
		}
	}

	void work(void *)
	{
		if (!began(esp_netif_init(), "its base") || !began(esp_event_loop_create_default(), "events") || !start())
		{
			vTaskDelete(nullptr);
			return;
		}
		tell_the_screen();
		static box::Guests guests(*crossing);
		if (!guests.ready())
		{
			ESP_LOGE(TAG, "Nobody can come in");
		}
		const int agio = socket(AF_INET, SOCK_DGRAM, 0);
		sockaddr_in at = {};
		at.sin_family = AF_INET;
		at.sin_port = htons(AGIO);
		at.sin_addr.s_addr = htonl(INADDR_ANY);
		const bool listens = (agio >= 0) && (0 == bind(agio, reinterpret_cast<const sockaddr *>(&at), sizeof(at)));
		for (;;)
		{
			guests.update();
			std::uint8_t message[64];
			for (int size = 1; listens && (size > 0);)
			{
				size = recv(agio, message, sizeof(message), MSG_DONTWAIT);
				const auto to = box::new_network(message, (size > 0) ? static_cast<std::size_t>(size) : 0);
				if (to && (*to != kept()))
				{
					keep(*to);
					crossing->all_left("it moves to another network");
					live_in(*to);
				}
			}
			vTaskDelay(1); // whatever happens, the others have their turn
		}
	}
}

void network::begin(std::shared_ptr<box::Crossing> crossingToUse, const Chip &chipToUse)
{
	crossing = std::move(crossingToUse);
	chip = chipToUse;
	if (pdPASS != xTaskCreate(work, "network", 8192, nullptr, 5, nullptr))
	{
		ESP_LOGE(TAG, "No network: no memory for it");
	}
}
