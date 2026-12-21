import { register } from 'node:module';
import { pathToFileURL } from 'node:url';

register('./snapshot-hook.mjs', import.meta.url, {
  data: { target: pathToFileURL(process.env.GAME_FACTORY_OFFICE_SERVER).href },
});
